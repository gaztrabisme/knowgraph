import json
import pytest

from knowgraph import pilot_tiebreak as t


def fixture():
    ids = [f"hidden-{i}" for i in range(6)]
    data = dict(
        cases=[
            dict(
                id="opaque",
                query="Which fruit is red?",
                language_filter="en",
                synthetic=True,
                split="diagnostic",
                approved=False,
                candidate_ids=ids,
                notes="secret",
            )
        ],
        spans=[
            dict(
                passage_id=i,
                text="Bright red apple",
                work_id="orchard",
                edition="edition / private.zip",
                lang="en",
                source="/home/secret",
            )
            for i in ids
        ],
    )
    registry = {
        ("orchard", "en"): dict(status="included", edition="edition / private.zip")
    }
    votes = [
        {
            ("opaque", ids[i]): dict(grade=g, authority=True, unanswerable=j == 0)
            for i, g in enumerate(gs)
            if g is not None
        }
        for j, gs in enumerate(([1, 3, 1, 2, 0, 3], [2, 0, 1, 3, 1, None]))
    ]
    return data, votes, registry


def setup(tmp_path, monkeypatch):
    (tmp_path / "pilot").mkdir(mode=0o700)
    monkeypatch.setattr(t, "eligible", lambda home: (*t.select(*fixture()), ["a", "b"]))
    counts, lookup, pairs = t.prepare(tmp_path)
    return tmp_path / "pilot/tiebreak", counts, lookup, pairs


def test_blind_packet(tmp_path, monkeypatch):
    folder, summary, lookup, pairs = setup(tmp_path, monkeypatch)
    assert summary["crossing"] == 2 and summary["questions"] == 1
    assert (
        summary["ordinal_only"] == 2
        and summary["agreement"] == 1
        and summary["missing"] == 1
    )
    assert set(pairs) == {("opaque", "hidden-0"), ("opaque", "hidden-1")}
    raw = (folder / "blind.json").read_text()
    rows = json.loads(raw)
    assert set(lookup) == {x["key"] for x in rows}
    assert all(
        x.keys() == {"query", "lang", "work", "edition", "text", "key"} for x in rows
    )
    assert all(
        x["edition"] == "edition" and x["text"] == "Bright red apple" for x in rows
    )
    for term in (
        "hidden",
        "opaque",
        "secret",
        ".zip",
        "grade",
        "authority",
        "qwen",
        "nemo",
    ):
        assert term not in raw
    assert all(p.stat().st_mode & 0o777 == 0o400 for p in folder.iterdir())
    assert t.prepare(tmp_path) == (summary, lookup, pairs)
    assert not (folder / "majority.json").exists()


def test_import_and_no_replace(tmp_path, monkeypatch):
    folder, summary, lookup, pairs = setup(tmp_path, monkeypatch)
    path = tmp_path / "answers.json"
    answers = {k: 2 if p[1] == "hidden-0" else 1 for k, p in lookup.items()}
    key = next(iter(answers))
    for bad in (True, False, None, 1.5, "3", 4, -1, {}):
        path.write_text(json.dumps({**answers, key: bad}))
        with pytest.raises(ValueError):
            t.ingest(tmp_path, path)
    for raw in (
        "{}",
        json.dumps(dict(answers, extra=1)),
        json.dumps(answers)[:-1] + ', "' + key + '":1}',
    ):
        path.write_text(raw)
        with pytest.raises(ValueError):
            t.ingest(tmp_path, path)
    assert not (folder / "majority.json").exists()
    path.write_text(json.dumps(answers))
    counts = t.ingest(tmp_path, path)
    assert counts["relevant"] == counts["nonrelevant"] == 1
    assert counts["resolved_ordinal"] == counts["unresolved_ordinal"] == 1
    assert t.ingest(tmp_path, path) == counts
    path.write_text(json.dumps({k: 3 for k in lookup}))
    with pytest.raises(ValueError):
        t.ingest(tmp_path, path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("text", "email private@example.invalid"),
        ("text", "/Users/secret/file"),
        ("text", "https://example.invalid"),
        ("derived", True),
        ("lang", "vi"),
        ("edition", "changed"),
    ],
)
def test_scrub(field, value):
    data, votes, registry = fixture()
    data["spans"][0][field] = value
    with pytest.raises((ValueError, KeyError)):
        t.select(data, votes, registry)


def test_stale(tmp_path, monkeypatch):
    folder, *_ = setup(tmp_path, monkeypatch)
    monkeypatch.setattr(
        t, "eligible", lambda home: (*t.select(*fixture()), ["new", "b"])
    )
    with pytest.raises(ValueError):
        t.prepare(tmp_path)
    monkeypatch.setattr(t, "eligible", lambda home: (*t.select(*fixture()), ["a", "b"]))
    blind = folder / "blind.json"
    blind.chmod(0o600)
    blind.write_bytes(b"[]")
    blind.chmod(0o400)
    with pytest.raises(ValueError):
        t.prepare(tmp_path)


def test_version_check(tmp_path):
    (tmp_path / "pilot").mkdir(mode=0o700)
    (tmp_path / "pilot/version.txt").write_text(t.ann.HISTORICAL + "\n")
    with pytest.raises(ValueError):
        t.prepare(tmp_path)
    assert not (tmp_path / "pilot/tiebreak").exists()
