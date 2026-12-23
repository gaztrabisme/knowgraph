"""Synthetic sources only. No pilot cases, credentials or private artifacts."""

from contextlib import closing
from datetime import date
from hashlib import sha256
import json
import sqlite3

import numpy as np
import pytest

from knowgraph import (
    sentence_align as sa,
    sentence_align_match as sm,
    sentence_align_units as su,
)


def passage(text, lang="en", pid="a", work="w", **updates):
    return dict(
        dict(
            passage_id=pid,
            work_id=work,
            lang=lang,
            chapter_id="one",
            edition="v1",
            source_sha256=sha256(text.encode()).hexdigest(),
            start_offset=0,
            end_offset=len(text),
            eligible=True,
            title=None,
        ),
        **updates,
    )


def unit(uid, lang, **updates):
    row = passage(f"Example sentence {uid}.", lang)
    row.update(
        text=f"Example sentence {uid}.", unit_id=uid, kind="prose", duplicate=False
    )
    return dict(row, **updates)


def test_offsets_punctuation_and_wraps():
    text = "Dr. Reed paid 1.75. “Why?”\r\nHe tried\nagain.\n\nHỏi: Thật sao?\nSư phụ: Đúng rồi!\n问：可以吗？\n师：可以。"
    actual = [(text[a:b], kind) for a, b, kind in su.boundaries(text)]
    assert actual == [
        ("Dr. Reed paid 1.75.", "prose"),
        ("“Why?”", "prose"),
        ("He tried\nagain.", "prose"),
        ("Hỏi: Thật sao?", "question"),
        ("Sư phụ: Đúng rồi!", "answer"),
        ("问：可以吗？", "question"),
        ("师：可以。", "answer"),
    ]
    verse = "# A poem\nFirst line,\nSecond line!\n\nThird line"
    assert [kind for _, _, kind in su.boundaries(verse, verse=True)] == [
        "heading",
        "verse",
        "verse",
        "verse",
    ]
    raw = "word " * 470
    parts = list(su.boundaries(raw))
    assert max(b - a for a, b, _ in parts) <= 700
    assert "".join(raw[a:b] for a, b, _ in parts).replace(" ", "") == raw.replace(
        " ", ""
    )


def test_union_preserves_clips_and_raw_markdown():
    doc = "An example sentence crossed the boundary. Another follows."
    x = passage(doc, end_offset=14)
    y = passage(doc, pid="b", start_offset=7)
    units, clips = su.split_document([y, x], doc, set())
    assert len(units) == 2
    assert clips == [
        ("a", units[0]["unit_id"], 0, 14),
        ("b", units[0]["unit_id"], 7, 41),
        ("b", units[1]["unit_id"], 42, len(doc)),
    ]
    assert all(r["text"] == doc[r["start_offset"] : r["end_offset"]] for r in units)
    assert su.split_document([x, y], doc, set()) == (units, clips)
    with pytest.raises(ValueError):
        su.split_document([x], doc + "!", set())


def test_omission_and_script_boundaries():
    raw = "Alpha text\n中間\nOmega text"
    a = passage(raw, end_offset=10)
    b = passage(raw, pid="b", start_offset=11, end_offset=13, eligible=False)
    c = passage(raw, pid="c", start_offset=14)
    rows, clips = su.split_document([a, b, c], raw, set())
    assert [r["text"] for r in rows] == ["Alpha text", "Omega text"]
    assert {pid for pid, *_ in clips} == {"a", "c"}
    with pytest.raises(ValueError):
        su.split_document([dict(b, eligible=True)], raw, set())
    assert not sm.clipped("abcdef ghijkl", 0, 6)
    assert sm.clipped("abcdef ghijkl", 0, 5)
    assert not sm.clipped("春夏秋冬", 0, 2)
    assert sm.clipped("春夏秋冬", 0, 1)
    assert sm.clipped("abcdef ghijklm", 0, 6)
    assert not sm.clipped("ok", 0, 2)


def test_direct_evidence_skip_repeat_and_no_transitive_claim():
    rows = [unit("x", "en"), unit("y", "vi"), unit("z", "zh-Hans")]
    vectors = {
        "x": np.array([0.8, 0.6]),
        "y": np.array([1.0, 0]),
        "z": np.array([0.8, -0.6]),
    }
    slots, edges, _, counts, _ = sm.match(rows, vectors, set())
    assert {(x, y) for x, y, *_ in edges} == {
        ("x", "y"),
        ("y", "x"),
        ("z", "y"),
        ("y", "z"),
    }
    assert slots["x", "zh-Hans"][0] == "uncertain"
    assert counts["control_slots"] == counts["same_slots"] == 4
    assert sm.match(list(reversed(rows)), vectors, set())[1] == edges
    slots, edges, *_ = sm.match(rows, vectors, {("y", "x")})
    assert len(edges) == 2
    assert slots["x", "vi"] == slots["y", "en"] == ("withheld", "prior_review")
    other = unit("w", "en", text=rows[0]["text"], start_offset=80, end_offset=100)
    vectors["w"] = vectors["x"]
    slots, edges, *_ = sm.match([rows[0], rows[1], other], vectors, set())
    assert not edges and slots["x", "vi"][1] == "repeated_text"
    slots, edges, *_ = sm.match(
        [rows[0], rows[1], dict(other, duplicate=True)],
        vectors,
        set(),
        withheld={("w", "zh-Hans")},
    )
    assert len(edges) == 2 and slots["w", "vi"][1] == "layout_duplicate"
    assert slots["x", "zh-Hans"] == ("withheld", "target_script")


def test_weak_isolated_singleton_and_reciprocal_split():
    x = unit("x", "en")
    y = unit("y", "vi")
    vectors = {"x": np.array([1.0, 0]), "y": np.array([0.71, np.sqrt(1 - 0.71**2)])}
    slots, edges, _, counts, _ = sm.match([x, y], vectors, set())
    assert not edges and counts["control_slots"] == 2
    assert slots["x", "vi"] == slots["y", "en"] == ("uncertain", "precision_gate")
    z = unit("z", "vi", start_offset=31, end_offset=50)
    vectors["y"] = vectors["z"] = vectors["x"]
    slots, edges, *_ = sm.match([x, y, z], vectors, set())
    assert len(edges) == 4
    assert {r[-2] for r in edges} == {"1:N", "N:1"}
    assert slots["x", "vi"] == ("partial", "boundary_group")
    slots, edges, *_ = sm.match([x, y, z], vectors, {("z", "x")})
    assert not edges and slots["y", "en"][1] == "prior_review"
    slots, edges, *_ = sm.match([x, y, dict(z, chapter_id="two")], vectors, set())
    assert not edges and slots["x", "vi"][1] == "chapter_boundary"


def test_event_corrob_and_anchor_dependencies():
    d = date(2020, 11, 23)
    assert sm.dated("November 23, 2020", "en", d)
    assert sm.dated("二零二零年十一月二十三日", "zh-Hans", d)
    assert not sm.dated("November 23, 2019", "en", d)
    assert sm.dependent(
        {"bad"}, {"alt": (0, 0, 0, "bad", "oth"), "kept": (0, 0, 0, "x", "y")}
    ) == {"bad", "alt"}


def test_batched_cache_resume_and_reject_invalid(tmp_path, monkeypatch):
    class Local:
        def encode(self, texts, **options):
            assert texts == ["same words"]
            assert options["prompt_name"] == "Document"
            return np.eye(1, su.store.DIM)

    monkeypatch.setattr(su.store, "encoder", Local)
    rows = [unit("s", "en", text="same   words"), unit("t", "en", text="same\nwords")]
    vectors = su.batches(tmp_path, rows, encode=True)
    assert np.array_equal(vectors["s"], vectors["t"])
    monkeypatch.setattr(su.store, "encoder", None)
    assert np.array_equal(su.batches(tmp_path, rows)["s"], vectors["s"])
    with pytest.raises(ValueError):
        su.batches(tmp_path, [unit("s", "en", text="<|image|>")])
    with pytest.raises(ValueError):
        su.batches(tmp_path, [unit("s", "en", text="not cached")])


def test_real_sql_reader_clip_suppression_and_pins(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    folder = su.directory(root / "sentences")
    path = folder / "alignment.sqlite"
    docs = root / "markdown/philosophy"
    docs.mkdir(parents=True)
    monkeypatch.setattr(sa.pc, "DATA", root)
    monkeypatch.setattr(sa, "_metadata", lambda root: ({"version": "test"}, {}))
    doc = "A single source sentence."
    second = "A corresponding sentence."
    (docs / "w.en.md").write_text(doc)
    (docs / "w.vi.md").write_text(second)
    passages = [
        passage(doc, end_offset=3),
        passage(doc, pid="b", start_offset=3),
        passage(second, "vi", "c"),
    ]
    left, m = su.split_document(passages[:2], doc, set())
    right, n = su.split_document(passages[2:], second, set())
    units = left + right
    vals = {u["unit_id"]: np.ones(1) for u in units}
    output = sm.match(units, vals, set())
    sa._write(path, {"version": "test"}, passages, units, m + n, *output)
    second_copy = folder / "replay.sqlite"
    sa._write(
        second_copy, {"version": "test"}, passages[::-1], units[::-1], n + m, *output
    )
    assert second_copy.read_bytes() == path.read_bytes()
    path.chmod(0o400)
    checksum = sa.pc._hash(path)
    marker = folder / "alignment.sha256"
    marker.write_text(checksum + "\n")
    marker.chmod(0o400)
    with pytest.raises(ValueError):
        sa.lookup("b", home=root)
    records = list(sa.iter_records(home=root, release=False))
    assert records[0]["units"][0]["clip_text"] == doc[:3]
    assert 0 < records[0]["units"][0]["clip_fraction"] < 0.5
    assert records[0]["units"][0]["slots"]["vi"]["reason"] == "small_clip"
    assert records[1]["units"][0]["slots"]["vi"]["targets"][0]["text"] == second
    assert not records[1]["units"][0]["slots"]["vi"]["certified"]
    assert len(list(sa.iter_units(home=root, release=False))) == 2
    assert sa.lookup("absent", home=root, release=False) is None
    a, b = [u["unit_id"] for u in units]
    monkeypatch.setattr(sa, "SNAPSHOT", checksum)
    q = su.directory(folder / "audit") / "quarantine.json"
    q.write_text(json.dumps(dict(snapshot_sha256=checksum, pairs=[[b, a]])))
    q.chmod(0o400)
    monkeypatch.setattr(sa, "QUARANTINE", sa.pc._hash(q))
    assert sa.lookup_unit(a, home=root)["slots"]["vi"]["reason"] == "independent_review"
    assert sa.lookup("c", home=root)["units"][0]["slots"]["en"]["targets"] == []
    checked = sa.check(home=root)
    assert checked["blocked_slots"] == 2
    assert checked["edges"] == "0" and checked["pre_review_edges"] == "2"
    assert checked["linked_slots"] == 0
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        with pytest.raises(ValueError):
            sa.quarantine(db, [["missing", b]])
        with pytest.raises(ValueError):
            sa.quarantine(db, [[a, b], [b, a]])
    monkeypatch.setattr(sa, "QUARANTINE", "changed")
    with pytest.raises(ValueError):
        sa.lookup("b", home=root)


@pytest.mark.parametrize("structure", ["signed", "full_pdf"])
def test_signed_metadata_and_inline_reference(structure):
    text = "Reading\nA phrase with note\n1\nand its ending.\nAuthor\nApril 2, 2000"
    result = [
        (text[x:y], kind) for x, y, kind in su.boundaries(text, structure=structure)
    ]
    assert result == [
        ("Reading", "heading"),
        ("A phrase with note\n1\nand its ending.", "prose"),
        ("Author", "heading"),
        ("April 2, 2000", "heading"),
    ]
    text = "Talk\nSpeaker\nApril 2, 2000\nA complete thought."
    assert [k for _, _, k in su.boundaries(text, structure="lecture")] == [
        "heading"
    ] * 3 + ["prose"]


def test_cross_publication_requires_direct_supported_order():
    left = [
        unit(
            f"x{i}",
            "en",
            passage_id=f"x{i}",
            start_offset=i * 50,
            eligible=True,
            repeat=False,
        )
        for i in range(2)
    ]
    right = [
        unit(
            f"y{i}",
            "vi",
            passage_id=f"y{i}",
            start_offset=i * 50,
            eligible=True,
            repeat=False,
            work_id="public",
        )
        for i in range(2)
    ]
    vectors = {
        p["unit_id"]: np.eye(2)[i]
        for group in [left, right]
        for i, p in enumerate(group)
    }
    _, direct, *_ = sm.match(left + right, vectors, set())
    assert direct == []
    lead = ("w", "en", "one", "public", "pub", "2000-04-02", left, right)
    slots, links, windows, counts, leads = sm.match(
        left + right, vectors, set(), aliases=[lead]
    )
    assert len(links) == 4 and counts["cross_edges"] == 4 and not windows
    assert len(leads) == 1 and all(e[-2] == "1:1" for e in links)
    assert all(
        slots[x, lang] == ("partial", "cross_work_overlap") for x, _, lang, *_ in links
    )
    assert not sm._comparison(left[:1], right[:1], vectors, set(), cross=True)[1]


def test_projection_counts_disjoint_scopes(monkeypatch):
    monkeypatch.setattr(
        sa.pc,
        "iter_records",
        lambda **_: iter(
            [
                {
                    "source": {"passage_id": "x"},
                    "slots": {"vi": {"targets": [1]}, "zh-Hans": {"targets": [2]}},
                }
            ]
        ),
    )

    def projection():
        for i, pid in enumerate(("x", "y")):
            yield {
                "source": {"passage_id": pid, "lang": "en", "recovered": False},
                "units": [
                    {
                        "slots": {
                            "vi": {
                                "targets": [{"recovered": i == 1}],
                                "cross_work": False,
                            },
                            "zh-Hans": {
                                "targets": [{"recovered": False}] if i else [],
                                "cross_work": True,
                            },
                        }
                    }
                ],
            }

    monkeypatch.setattr(sa, "iter_records", lambda **_: projection())
    assert sa.coverage()["totals"] == dict(
        slots=4,
        baseline=2,
        sentence=3,
        both=1,
        new_only=2,
        old_only=1,
        same_original=1,
        recovered=1,
        cross_work=1,
    )
