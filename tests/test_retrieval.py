"""Local fixture checks. No downloads or study collection needed."""

import json
from hashlib import sha256

import numpy as np
import pytest

from knowgraph import benchmark, ingest, retrieval, store


@pytest.fixture(autouse=True)
def sandbox(monkeypatch, tmp_path):
    monkeypatch.setenv("KNOWGRAPH_INDEX_DIR", str(tmp_path / "index"))


def _rows():
    for i, (lang, text) in enumerate(
        [
            ("vi", "Bản đồ sao sáng"),
            ("zh-Hans", "地图显示星星"),
            ("en", "A star chart"),
        ]
    ):
        yield (
            f"p{i}",
            "atlas",
            lang,
            "chapter",
            "Stars",
            "1",
            "source.md",
            sha256(text.encode()).hexdigest(),
            0,
            len(text),
            text,
        )


def test_scoped_search_and_chapter():
    ingest.build("sample", _rows())
    ingest.build("demo", ingest.demo_rows())
    assert retrieval.search("sundial", collection="sample") == []
    assert retrieval.read_chunk("p0", collection="demo") is None
    assert retrieval.read_chunk("demo-1", collection="sample") is None
    assert retrieval.get_chapter("atlas", "chapter", collection="demo") == []
    assert retrieval.search("sundial", collection="demo")[0]["passage_id"] == "demo-1"
    assert retrieval.search("地图", collection="sample", language="zh-Hant") == []
    assert (
        retrieval.search("地图", collection="sample", language="zh")[0]["lang"]
        == "zh-Hans"
    )
    assert retrieval.search("sao", collection="sample", work="wrong") == []
    (match,) = retrieval.search("sao", collection="sample", work="atlas", language="vi")
    assert match["retrieval_mode"] == "lexical_only"
    chapter = retrieval.get_chapter("atlas", "chapter", collection="sample")
    assert all(item["collection"] == "sample" for item in chapter)
    assert {item["lang"] for item in chapter} == set(store.LANGUAGES)
    cited = retrieval.read_chunk(match["passage_id"], collection="sample")
    assert cited["text"] == "Bản đồ sao sáng"
    assert cited in chapter
    assert cited["source_sha256"] == sha256(cited["text"].encode()).hexdigest()
    assert retrieval.search("'* OR -", collection="sample") == []
    with pytest.raises(ValueError):
        retrieval.search("test", collection="../demo")
    with pytest.raises(FileExistsError):
        ingest.build("sample", _rows())


def test_restore_offsets_without_trusting_whitespace(tmp_path, monkeypatch):
    for name in ("markdown/philosophy", "chunks/philosophy", "philosophy"):
        (tmp_path / name).mkdir(parents=True)
    source = "Test 01\n\n\nsecond.\n"
    path = tmp_path / "markdown/philosophy/sample.vi.md"
    path.write_text(source)
    registry = {
        "works": [
            {
                "work_id": "sample",
                "languages": {
                    "vi": {"status": "included"},
                    "zh-Hant": {"status": "included"},
                    "zh-Hans": {"status": "included", "derived": True},
                    "en": {"status": "skipped"},
                },
            }
        ]
    }
    (tmp_path / "philosophy/works.json").write_text(json.dumps(registry))
    with pytest.raises(ValueError, match="registry changed"):
        list(ingest.study_rows(tmp_path))
    monkeypatch.setattr(
        ingest, "REGISTRY_SHA256", sha256(json.dumps(registry).encode()).hexdigest()
    )
    doc = {
        "work_id": "sample",
        "lang": "vi",
        "edition": "test",
        "children": [
            {
                "child_id": "p1",
                "metadata": {
                    "work_id": "sample",
                    "lang": "vi",
                    "section_key": "s",
                    "section_title": "S",
                },
                "text": "Test 01\nsecond.",
            }
        ],
    }
    (tmp_path / "chunks/philosophy/sample.vi.json").write_text(json.dumps(doc))
    (row,) = ingest.study_rows(tmp_path)
    assert row[-1] == source[row[-3] : row[-2]] == source.rstrip()
    assert row[-4] == sha256(path.read_bytes()).hexdigest()
    path.write_text("altered")
    with pytest.raises(ValueError, match="Unmatched"):
        list(ingest.study_rows(tmp_path))


def test_disallowed_language_blocks_publication():
    item = list(next(_rows()))
    item[2] = "zh-Hant"
    with pytest.raises(ValueError):
        ingest.build("sample", [tuple(item)])
    assert not store.directory("sample").exists()


def test_mislabeled_collection_or_model():
    ingest.build("demo", ingest.demo_rows())
    path = store.directory("demo")
    manifest = path / "manifest.json"
    data = json.loads(manifest.read_bytes())
    manifest.write_text(json.dumps(dict(data, collection="study_partner")))
    with pytest.raises(ValueError, match="identity"):
        retrieval.read_chunk("demo-1", collection="demo")
    manifest.write_text(json.dumps(dict(data, revision="stale")))
    with pytest.raises(ValueError, match="embedding model"):
        ingest.encode_batches("demo")


def test_finish_bf16_normalization_for_visual_cache(monkeypatch):
    class Encoder:
        def encode(self, inputs, **options):
            vec = np.zeros((len(inputs), store.DIM), dtype=np.float32)
            vec[:, 0] = [1.004 if x != "broken" else 0 for x in inputs]
            return vec

    monkeypatch.setattr(store, "encoder", lambda _: Encoder())
    out = store.embed(["sample"], query=True)
    np.testing.assert_allclose(np.linalg.norm(out, axis=1), [1.0])
    with pytest.raises(ValueError, match="Invalid embedding"):
        store.embed(["broken"])


def test_measure_depths_only_with_complete_coverage(monkeypatch):
    case = dict(
        group="vi", work_filter="zhuan-falun", query="test", target_chunk_id="gold"
    )
    monkeypatch.setattr(benchmark, "paired_cases", lambda: [case])

    def search(query, *, top_k, work, reranker, **opts):
        assert reranker == "off" and query == "test"
        mode = "hybrid_main_vectors_only"
        return [
            {
                "passage_id": "gold" if i == top_k - 1 else f"p{i}",
                "retrieval_mode": mode,
            }
            for i in range(top_k)
        ]

    monkeypatch.setattr(retrieval, "search", search)
    result = benchmark.replay(None)
    assert result["hits_at_3"] == {
        3: {"total": 1, "vi": 1},
        5: {"total": 0, "vi": 0},
    }
    with pytest.raises(RuntimeError, match="complete vector scope"):
        benchmark.replay(None, expanded=True)


def test_vector_publication_and_local_image(monkeypatch):
    from PIL import Image

    def embed(items, **opts):
        out = np.zeros((len(items), store.DIM), dtype=np.float32)
        for i, item in enumerate(items):
            out[i, 0 if opts.get("vision") or item.startswith("Bản") else 1] = 1.0
        return out

    monkeypatch.setattr(store, "embed", embed)
    monkeypatch.setattr(retrieval, "embed", embed)
    ingest.build("demo", _rows())
    image = Image.new("RGB", (8, 8))
    with pytest.raises(RuntimeError):
        retrieval.search(image, collection="demo")
    ingest.encode_batches("demo")
    ingest.encode_batches("demo")
    assert ingest.publish_vectors("demo") == 3
    hits = retrieval.search(image, collection="demo")
    assert hits[0]["passage_id"] == "p0" and hits[0]["retrieval_mode"] == "image"
    hits = retrieval.search("chart", collection="demo", language="en")
    assert len(hits) == 1 and hits[0]["retrieval_mode"] == "hybrid"
    with pytest.raises(TypeError):
        retrieval.search({"url": "https://example.invalid"}, collection="demo")


def test_vector_lock_falls_back_without_losing_scope(monkeypatch):
    from PIL import Image

    def unavailable(_):
        raise RuntimeError("Vector lock is busy")

    monkeypatch.setattr(retrieval, "_vectors", unavailable)
    ingest.build("example", _rows())
    vectors = store.directory("example") / "qdrant"
    vectors.mkdir()
    (vectors / "ready.json").write_text('{"count": 3}')
    (hit,) = retrieval.search("Stars", collection="example", language="en")
    assert hit["retrieval_mode"] == "lexical_only_vector_unavailable"
    assert hit["lang"] == "en" and hit["collection"] == "example"
    with pytest.raises(RuntimeError, match="Vector lock"):
        retrieval.search(Image.new("RGB", (8, 8)), collection="example")


def test_route_a_whole_pool(monkeypatch):
    chosen = []

    class Ranker:
        def rank(self, q, d, **opts):
            return [
                dict(corpus_id=i, score=1 / (i + 1)) for i in reversed(range(len(d)))
            ]

    def select(name):
        chosen.append(name)
        return Ranker()

    monkeypatch.setattr(retrieval, "_ranker", select)
    ingest.build("sample", _rows())
    assert retrieval.search("Stars", collection="sample")[0]["reranker"] == "off"
    monkeypatch.setenv("KNOWGRAPH_RERANKER", "language")
    result = retrieval.search("Stars", collection="sample", query_language="en")
    assert [r["reranker"] for r in result] == ["bge"] * 3
    retrieval.search("Stars", collection="sample", language="en", query_language="en")
    retrieval.search("Stars", collection="sample", language="en")
    retrieval.search("Stars", collection="sample", reranker="ascii")
    assert chosen == ["bge", "ettin", "bge", "ettin"]
    with pytest.raises(ValueError):
        retrieval.search("stars", collection="sample", reranker="other")
