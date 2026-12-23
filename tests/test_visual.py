"""No network weights or private material required."""

from hashlib import sha256
import json

import numpy as np
from PIL import Image
import pytest

from knowgraph import visual


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    root = base / "acquisition"
    root.mkdir()
    data = []
    for i, color in enumerate(["blue", "red"]):
        path = root / f"image-{i}.png"
        Image.new("RGB", (7, 7), color).save(path)
        data.append(
            dict(
                path=path.name,
                sha256=sha256(path.read_bytes()).hexdigest(),
                lang="vi",
                status="ok",
            )
        )
    manifest = base / "images.jsonl"
    manifest.write_text("".join(json.dumps(row) + "\n" for row in data))

    def embed(items, vision=False, query=False):
        assert vision != query
        v = np.zeros((1, visual.store.DIM), dtype="float32")
        v[0, 0 if query or items[0].getpixel((0, 0))[0] > 0 else 1] = 1.0
        return v

    monkeypatch.setattr(visual.store, "embed", embed)
    return manifest, root, base / "cache.sqlite"


def test_real_files_resume_and_text_lookup(fixture):
    assert visual.index(*fixture, limit=1) == dict(embedded=1, reused=0)
    assert visual.index(*fixture) == dict(embedded=1, reused=1)
    assert visual.index(*fixture) == dict(embedded=0, reused=2)
    r = visual.query("red", *fixture, k=1)[0]
    assert r["verified"] is False and r["kind"] == "visual_candidate"
    assert r["path"] == "image-1.png" and "text" not in r
    (fixture[1] / "image-1.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        visual.query("red", *fixture, k=1)


def test_excluded_and_symlink_assets(fixture):
    path = fixture[1] / "image-1.png"
    path.unlink()
    path.symlink_to(fixture[1] / "image-0.png")
    with pytest.raises(ValueError, match="regular file"):
        visual.index(*fixture)
    with pytest.raises(ValueError):
        visual._read(fixture[1], "../images.jsonl", "0" * 64)
    m = fixture[0]
    m.write_text(m.read_text().replace('"vi"', '"zh-Hant"'))
    with pytest.raises(ValueError, match="Unapproved"):
        visual.index(*fixture)


def test_size_and_dimensions(fixture, monkeypatch):
    monkeypatch.setattr(visual, "MAX_PIXELS", 1)
    with pytest.raises(ValueError, match="pixel budget"):
        visual.index(*fixture)
    monkeypatch.setattr(visual, "MAX_BYTES", 1)
    with pytest.raises(ValueError, match="byte budget"):
        visual.index(*fixture)
    with pytest.raises(ValueError):
        visual._vec(np.ones(3))
    with pytest.raises(ValueError):
        visual._vec(np.zeros(visual.store.DIM))


@pytest.mark.parametrize("use_zip", [True, False])
def test_importer_pages_have_distinct_embeddings(fixture, use_zip):
    import pymupdf as fitz
    import io
    import zipfile
    from knowgraph.acquisition import import_archive

    _, root, cache = fixture
    with fitz.open() as pdf:
        pdf.new_page(width=50, height=50)
        pdf.new_page(width=50, height=50)
        payload = pdf.tobytes()
    fmt = "zip" if use_zip else "pdf"
    if use_zip:
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("pages/1.pdf", payload)
        payload = b.getvalue()
    digest = sha256(payload).hexdigest()
    rel = f"blobs/{digest}.{fmt}"
    (root / "blobs").mkdir()
    (root / rel).write_bytes(payload)
    row = dict(
        status="ok",
        url="https://example.test/pages",
        lang="en",
        work_id="w",
        title="Scan",
        edition="2025",
        format=fmt,
        path=rel,
        sha256=digest,
    )
    (root / "manifest.jsonl").write_text(json.dumps(row) + "\n")
    out = root.parent / "candidates"
    assert import_archive(root, out)["images"] == 2
    m = out / "images.jsonl"
    assert visual.index(m, root, cache) == dict(embedded=2, reused=0)
    hits = visual.query("pages", m, root, cache)
    assert {h["page"] for h in hits} == {1, 2}
    assert all(not h["verified"] and h["sha256"] == digest for h in hits)
    tamper = json.loads(m.read_text().splitlines()[0])
    if use_zip:
        tamper["member"] = "bad"
    else:
        tamper["page"] = 3
    m.write_text(json.dumps(tamper) + "\n")
    with pytest.raises(ValueError):
        visual.index(m, root, cache)


def test_chrome_and_tampered_origins_excluded(fixture):
    manifest, root, cache = fixture
    row = json.loads(manifest.read_text().splitlines()[0])
    row.update(url="https://example.test/shared/print.gif")
    manifest.write_text(json.dumps(row) + "\n")
    assert visual.index(*fixture) == dict(embedded=0, reused=0)
    row.update(url="https://example.test/figure.png", format="png")
    (root / "manifest.jsonl").write_text(json.dumps(row) + "\n")
    row.update(
        url="https://example.test/unrelated.png",
        source=row["path"],
        raw_sha256=row["sha256"],
        verified=False,
        review_required=True,
    )
    manifest.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="provenance"):
        visual.index(*fixture)


def test_reader_chapter_locator_is_checked(fixture):
    from knowgraph.acquisition import import_archive

    manifest, root, cache = fixture
    data = (root / "image-1.png").read_bytes()
    raw = sha256(data).hexdigest()
    rel = f"blobs/{raw}.png"
    (root / "blobs").mkdir()
    (root / rel).write_bytes(data)
    url = "https://gb.falundafa.org/chigb/hy3pic/hy3-019.png"
    wrapper = "https://gb.falundafa.org/chigb/hy3_010.htm"
    row = dict(
        status="ok",
        url=url,
        lang="zh-Hans",
        work_id="hy3",
        title="Volume III",
        edition="",
        kind="image",
        reader="III",
        parent_url=wrapper,
        format="png",
        path=rel,
        sha256=raw,
    )
    (root / "manifest.jsonl").write_text(json.dumps(row) + "\n")
    out = root.parent / "reader-candidates"
    assert import_archive(root, out)["images"] == 1
    refs = out / "images.jsonl"
    visual.index(refs, root, cache)
    hit = visual.query("candidate", refs, root, cache, k=1)[0]
    assert (
        hit["reader"] == "III"
        and hit["reader_page"] == 10
        and hit["reader_url"] == wrapper
        and hit["url"] == url
    )
    forged = json.loads(refs.read_text())
    forged["reader_page"] = 19
    refs.write_text(json.dumps(forged) + "\n")
    with pytest.raises(ValueError, match="Reader page"):
        visual.query("candidate", refs, root, cache, k=1)
