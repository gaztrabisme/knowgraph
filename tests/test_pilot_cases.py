from collections import Counter
from hashlib import sha256

import pytest

from knowgraph import annotations as ann, pilot_cases as pc


def span(i):
    return dict(
        passage_id=f"p{i}",
        lang="en",
        text=f"Note {i}",
        start_offset=10 * i,
        end_offset=10 * i + len(f"Note {i}"),
        source_sha256="a" * 64,
        work_id=f"w{i}",
        chapter_id="ch",
        edition="ed",
    )


def choose(data, **kwargs):
    ids = list(data)
    r = dict(
        query="What wording?", slice="cross_work", structure=None, language_filter="en"
    )
    return pc.choose(
        r,
        dict(rrf=ids, lexical=ids[::-1], dense=ids[4:]),
        data,
        kwargs.get("unavailable", set()),
        kwargs.get("excluded_text", set()),
        kwargs.get("intervals", {}),
        Counter(),
    )


def test_blind_and_unique():
    rows = {x["passage_id"]: x for x in map(span, range(20))}
    rows["p5"]["work_id"] = "w4"
    rows["p6"]["text"] = "Note 4!"

    def options():
        return dict(
            unavailable={"p0"},
            excluded_text={"note1"},
            intervals={"a" * 64: [(19, 36)]},
        )

    c = choose(rows, **options())
    assert c == choose(rows, **options())
    # RRF, reverse lexical, dense, then a deeper RRF passage.
    assert set(c["candidate_ids"]) == {"p4", "p19", "p7", "p15"}
    assert c["candidate_ids"] == sorted(
        c["candidate_ids"], key=lambda pid: ann._digest([c["id"], pid])
    )
    assert (
        c["split"] == "diagnostic" and not c["approved"] and c["unanswerable"] is None
    )
    assert not set(c) & {"gold", "rank", "grade", "rrf", "method"}
    rows["p0"]["lang"] = "vi"
    with pytest.raises(ValueError, match="Filter"):
        choose(rows)


def test_insufficient_eligible_pool():
    rows = {x["passage_id"]: x for x in map(span, range(3))}
    assert len(choose(rows)["candidate_ids"]) == 3
    with pytest.raises(ValueError, match="Too few"):
        choose(rows, unavailable={"p1"})


def test_structure():
    assert pc.structure_ok("qa", dict(text="Q: x?\nA: y"))
    assert pc.structure_ok("qa", dict(text="Hỏi： x?\nSư phụ: y"))
    assert not pc.structure_ok("qa", dict(text="Q: x?"))
    assert pc.structure_ok("poem", dict(work_id="hong-yin", text="x\ny\nz"))
    assert not pc.structure_ok("poem", dict(work_id="w", text="x\ny\nz"))
    assert not pc.structure_ok("poem", dict(work_id="hong-yin", text="x"))


def test_fresh_questions_and_pins(tmp_path):
    q = dict(query="How far?")
    for rows, old in [
        ([q], [dict(query=" HOW  far！")]),
        ([q, q], []),
        ([dict(query="???")], []),
    ]:
        with pytest.raises(ValueError, match="Repeated"):
            pc.check_questions(rows, old)
    root = tmp_path / "pilot"
    root.mkdir()
    for name in ("frozen", "questions"):
        (root / (name + ".json")).write_bytes(b"{}")
    with pytest.raises(ValueError, match="Question"):
        pc.questions(root)
    with pytest.raises(ValueError, match="Frozen"):
        pc.build(tmp_path)


def snapshot(i, split):
    s = span(i)
    c = dict(
        id=f"case{i}",
        query=f"Question {i}?",
        language_filter="en",
        split=split,
        family=f"family{i}",
        concept=f"c{i}",
        approved=False,
        adjudicator=None,
        unanswerable=None,
        candidate_ids=[s["passage_id"]],
    )
    return dict(cases=[c], spans=[s], judgments=[], held_ids=[])


def test_pilot_quarantine(tmp_path, monkeypatch):
    monkeypatch.setattr(ann, "home_dir", lambda: tmp_path)
    root = tmp_path / "annotations"
    old = ann.save_version(root, snapshot(1, "diagnostic"))
    pilot = ann.save_version(root, snapshot(2, "diagnostic"))
    monkeypatch.setattr(ann, "HISTORICAL", old.name)
    monkeypatch.setattr(ann, "PILOT", pilot.name)
    clean = ann.save_version(root, snapshot(3, "test"))
    assert ann.load_version(clean)["version"] == clean.name
    for split in ("train", "dev", "test"):
        with pytest.raises(ValueError, match="Pilot candidate"):
            ann.save_version(root, snapshot(2, split))
    for k, v in (
        ("query", " question  2?"),
        ("family", "family2"),
        ("concept", "c2"),
        ("id", "pilot-copy"),
    ):
        data = snapshot(3, "test")
        data["cases"][0][k] = v
        with pytest.raises(ValueError):
            ann.save_version(root, data)
    for change in (dict(text="NOTE 2"), dict(start_offset=25, end_offset=31)):
        data = snapshot(3, "test")
        data["spans"][0].update(change)
        with pytest.raises(ValueError):
            ann.save_version(root, data)
    monkeypatch.setattr(ann, "PILOT", sha256(b"missing").hexdigest())
    with pytest.raises((OSError, ValueError)):
        ann.load_version(clean)
    assert ann.load_version(old)["version"] == old.name


def test_no_network():
    with pytest.raises(RuntimeError):
        pc.offline("socket.connect", ())
