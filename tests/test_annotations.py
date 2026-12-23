"""All review votes and excerpts here are synthetic."""

from copy import deepcopy
import pytest
from knowgraph import annotations as a


def fixture(split="dev"):
    return dict(
        version="f" * 64,
        cases=[
            dict(
                id="q",
                query="Question",
                language_filter="en",
                split=split,
                family="f",
                concept="c",
                candidate_ids=["p1", "p2"],
                shortlist=["p1"],
                approved=False,
                adjudicator=None,
                unanswerable=None,
            )
        ],
        spans=[
            dict(
                passage_id=f"p{i}",
                source_sha256="a" * 64,
                edition="one",
                chapter_id="chapter",
                work_id="book",
                lang="en",
                start_offset=i * 10,
                end_offset=i * 10 + len(t),
                text=t,
            )
            for i, t in ((1, "first"), (2, "other"))
        ],
        judgments=[],
    )


def votes(grade=2, unanswerable=False):
    return [
        dict(
            case_id="q",
            passage_id=p,
            grade=g,
            wording=True,
            translation=False,
            authority=False,
            unanswerable=unanswerable,
        )
        for p, g in (("p1", grade), ("p2", 0))
    ]


def test_blind_and_partial():
    original = fixture()
    reviewed = a.submit(original, "owner", votes()[:1])
    assert original["judgments"] == [] and reviewed["parent"] == original["version"]
    assert a.preview(reviewed, "q")["remaining"] == 1
    batch = a.preview(reviewed, "q", "peer", limit=1)
    assert batch["remaining"] == 2 and batch["candidates"] == [original["spans"][0]]
    assert set(batch) == {
        "case_id",
        "query",
        "language_filter",
        "remaining",
        "candidates",
    }
    assert not a.resolved(reviewed, "q")
    with pytest.raises(ValueError):
        a.approve(reviewed, "q", False)
    reviewed = a.submit(reviewed, "owner", votes()[1:])
    assert not a.resolved(reviewed, "q")
    approved = a.approve(reviewed, "q", False)
    assert a.resolved(approved, "q")["p1"]["grade"] == 2
    with pytest.raises(ValueError):
        a.submit(approved, "peer", votes())


def test_locked_and_conflicts():
    once = a.submit(fixture("test"), "owner", votes())
    with pytest.raises(ValueError):
        a.approve(once, "q", False, True)
    with pytest.raises(ValueError):
        a.submit(once, "owner", votes())
    split = a.submit(a.submit(once, "peer", votes()[:1]), "third", votes()[1:])
    with pytest.raises(ValueError):
        a.approve(split, "q", False)
    assert a.resolved(a.approve(a.submit(once, "peer", votes()), "q", False), "q")
    other = votes()
    other[0]["translation"] = True
    conflict = a.submit(once, "peer", other)
    with pytest.raises(ValueError):
        a.approve(conflict, "q", False)
    assert (
        a.resolved(a.approve(conflict, "q", False, True), "q")["p1"]["translation"]
        is False
    )


@pytest.mark.parametrize("value", [True, -1, 4, "2", 0.5])
def test_grade(value):
    with pytest.raises(ValueError):
        a.submit(fixture(), "owner", votes(value))


def test_answerability():
    with pytest.raises(ValueError):
        a.submit(fixture(), "owner", votes(2, True))
    with pytest.raises(ValueError):
        a.submit(fixture(), "owner", [votes(0, True)[0], votes()[1]])
    data = a.submit(fixture(), "owner", votes(1, True))
    with pytest.raises(ValueError):
        a.approve(data, "q", False)
    assert a.resolved(a.approve(data, "q", True), "q")


def test_short(tmp_path):
    base = fixture("diagnostic")
    short = a.shortlist(base)
    assert (
        short["coverage"] == "shortlist_only"
        and len(short["spans"]) == 1
        and len(base["spans"]) == 2
    )
    voted = a.submit(short, "owner", votes()[:1])
    approved = a.approve(voted, "q", False)
    root = tmp_path / "annotations"
    path = a.save_version(root, approved)
    assert path.name == approved["version"] and a.load_version(path) == approved
    assert a.save_version(root, approved) == path
    raw = path / "dataset.json"
    raw.chmod(0o600)
    raw.write_bytes(raw.read_bytes() + b" ")
    with pytest.raises(ValueError):
        a.load_version(path)
    with pytest.raises(ValueError):
        a.save_version(root, approved)
    short["cases"][0]["split"] = "test"
    with pytest.raises(ValueError):
        a.validate(short)


@pytest.mark.parametrize(
    "kind", ["family", "concept", "query", "overlap", "text", "id", "legacy", "held"]
)
def test_cross(kind):
    data = fixture()
    old = data["cases"][0]
    old.update(candidate_ids=["p1"], shortlist=[])
    new = dict(
        old,
        id="next",
        query="second",
        family="second",
        concept="second",
        split="test",
        candidate_ids=["p2"],
    )
    data["cases"].append(new)
    a.validate(data)
    if kind in ("family", "concept", "query"):
        new[kind] = " " + old[kind].upper()
    elif kind == "overlap":
        data["spans"][1].update(start_offset=14, end_offset=19)
    elif kind == "text":
        data["spans"][1].update(text="FIRST")
    elif kind == "id":
        new["candidate_ids"] = ["p1"]
    elif kind == "held":
        data["held_ids"] = ["p1"]
    else:
        new["legacy"] = True
    with pytest.raises(ValueError):
        a.validate(data)


def test_quarantine(tmp_path, monkeypatch):
    root = tmp_path / "annotations"
    monkeypatch.setattr(a, "home_dir", lambda: tmp_path)
    baseline = fixture("diagnostic")
    baseline["held_ids"] = []
    seed = a.save_version(root, baseline)
    monkeypatch.setattr(a, "HISTORICAL", seed.name)
    new = deepcopy(baseline)
    new["cases"][0].update(
        id="new", split="test", family="new", concept="new", query="fresh"
    )
    with pytest.raises(ValueError, match="Historical"):
        a.save_version(root, new)
    for s in new["spans"]:
        s["passage_id"] += "-new"
    new["cases"][0].update(candidate_ids=["p1-new", "p2-new"], shortlist=[])
    with pytest.raises(ValueError, match="Cross-split"):
        a.save_version(root, new)
