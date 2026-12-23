from hashlib import sha256
import json
import sqlite3

import numpy as np
import pytest

from knowgraph import parallel_corpus as pc, parallel_windows as pw


def row(pid, lang, index=0, **updates):
    text = f"source {pid}"
    rec = dict(
        passage_id=pid,
        work_id="w",
        lang=lang,
        edition="sample",
        chapter_id="one",
        start_offset=index * 10,
        end_offset=index * 10 + len(text),
        eligible=True,
        text=text,
        repeat=False,
        source_sha256=sha256(text.encode()).hexdigest(),
    )
    return dict(rec, **updates)


def test_exterior_competitor_excludes_only_immediate_neighbors():
    raw = np.array([[21, 23, 25, 29, 31], [1, 6, 7, 3, 7]])
    out = pc._outside(raw)
    assert out.tolist() == [[31, 31, 31, 23, 25], [7, 7, 7, 6, 7]]


def test_no_chain_inference_or_cross_work():
    rows = [
        row("a", "en"),
        row("b", "vi"),
        row("c", "zh-Hans"),
        row("d", "vi", work_id="other"),
    ]
    vectors = {
        "a": np.array([0.8, 0.6]),
        "b": np.array([1.0, 0]),
        "c": np.array([0.8, -0.6]),
        "d": np.array([0.8, 0.6]),
    }
    slots, links, groups = pc.align(rows, vectors)
    assert len(slots) == 8
    assert {edge[:2] for edge in links} == {
        ("a", "b"),
        ("b", "a"),
        ("b", "c"),
        ("c", "b"),
    }
    assert groups["a"] == groups["c"] and groups["a"] != groups["d"]
    assert slots["a", "zh-Hans"][0] == "uncertain"
    assert slots["d", "en"] == ("missing", "language_absent")
    assert pc.align(list(reversed(rows)), vectors) == (slots, links, groups)


def test_many_shapes_have_direct_edges_only():
    sim = np.array([[0.83, 0.812, 0.16], [0.40, 0.838, 0.13]])
    left = [row(str(i), "en", i) for i in range(2)]
    right = [row("t" + str(i), "vi", i) for i in range(3)]
    signals = pc.evidence(left, right, sim)
    many = next(b for b in pc.blocks(signals) if (b.n, b.m) == (2, 2))
    assert {(e.x, e.y) for e in many.edges} == {(0, 0), (0, 1), (1, 1)}
    one = [row("a", "en")]
    two = [row("b", "vi"), row("c", "vi", 1)]
    vectors = {r["passage_id"]: np.array([1.0, 0.0]) for r in one + two}
    slots, links, _ = pc.align(one + two, vectors)
    assert {e[-2] for e in links} == {"1:N", "N:1"}
    assert slots["a", "vi"] == ("partial", "boundary_group")
    assert len(links) == 4


def test_chain_skips_gaps_and_avoids_crossings():
    a = pc.Block(0, 0, 1, 1, (), 5)
    b = pc.Block(3, 2, 1, 1, (), 5)
    c = pc.Block(2, 3, 1, 1, (), 4)
    d = pc.Block(3, 1, 1, 1, (), 3)
    assert pc.chain([a, b, c, d], 4, 4) == [a, b]


def test_withheld_and_repeated_rows_never_link():
    rows = [
        row("a", "en"),
        row("b", "vi", text="same"),
        row("c", "vi", 1, text="Same "),
        row("x", "zh-Hans", eligible=False),
    ]
    slots, edges, _ = pc.align(rows, {r["passage_id"]: np.ones(1) for r in rows})
    assert not edges
    assert slots["a", "zh-Hans"] == ("withheld", "target_script")
    assert slots["x", "vi"] == ("withheld", "source_script")
    assert slots["c", "en"] == ("uncertain", "repeated_text")


def test_layout_requires_exact_repeated_page_and_edition(monkeypatch):
    part = "Example content\n" * 30
    raw = part + part
    digest = sha256(raw.encode()).hexdigest()
    monkeypatch.setattr(pw, "FOUR_UP", digest)

    def item(i, start, **kw):
        s = row(
            str(i),
            "zh-Hans",
            work_id="zhuan-falun",
            edition="4合1 / fixture",
            source_sha256=digest,
            start_offset=start,
            end_offset=start + 15,
            text=raw[start : start + 15],
        )
        return dict(s, **kw)

    a, b, c = item(1, 0), item(2, 20), item(3, len(part))
    assert pw.layout_exclusions([a, b, c], raw)["3"][0] == "1"
    assert not pw.layout_exclusions([a, c], raw)
    assert not pw.layout_exclusions([a, b, dict(c, chapter_id="other")], raw)
    assert not pw.repeated_page(
        "word word",
        row("a", "en", text="word", start_offset=0, end_offset=4),
        row("b", "en", text="word", start_offset=5, end_offset=9),
    )
    with pytest.raises(ValueError):
        pw.layout_exclusions([a, b, dict(c, edition="other")], raw)


def test_pooled_windows_require_direct_endpoints_and_both_flanks():
    x = [row(str(i), "en", i) for i in range(3)]
    y = [row(str(i + 3), "vi", i) for i in range(4)]
    a = np.eye(4)[:3]
    b = np.array(
        [
            [1, 0, 0, 0],
            [0, 0.70, 0, np.sqrt(0.51)],
            [0, 0.70, 0, -np.sqrt(0.51)],
            [0, 0, 1, 0],
        ]
    )
    signals = []
    pc.evidence(x, y, a @ b.T, signals)
    path = [pc.Block(0, 0, 1, 1, (), 1), pc.Block(2, 3, 1, 1, (), 1)]
    windows = {}
    result = pw.extend(path, x, y, a, b, signals, windows)
    assert len(windows) == 1 and len(result) == 3
    assert pw.extend(path[:1], x, y, a, b, signals, {}) == path[:1]
    signals[0][1, 2] = 500000
    assert pw.extend(path, x, y, a, b, signals, {}) == path


def test_release_quarantine_is_bidirectional_and_fail_closed(tmp_path, monkeypatch):
    home = tmp_path
    data = home / "data"
    monkeypatch.setattr(pc, "DATA", data)
    monkeypatch.setattr(pc, "_inputs", lambda home: "test")
    docs = data / "markdown/philosophy"
    docs.mkdir(parents=True)
    rows = [row("a", "en"), row("b", "vi"), row("x", "zh-Hans", eligible=False)]
    for r in rows:
        (docs / f"w.{r['lang']}.md").write_text(r["text"])
    folder = home / "alignment/combined"
    folder.mkdir(mode=0o700, parents=True)
    db = folder / "parallel.sqlite"
    pc._write(
        db,
        "test",
        rows,
        *pc.align(rows, {r["passage_id"]: np.ones(1) for r in rows}),
        variant="combined",
    )
    digest = pc._hash(db)
    signature = folder / "parallel.sha256"
    signature.write_text(digest + "\n")
    db.chmod(0o400)
    signature.chmod(0o400)
    monkeypatch.setattr(pc, "SELECTED", "combined")
    monkeypatch.setattr(pc, "SELECTED_SHA", digest)
    with pytest.raises(ValueError):
        pc.lookup("a", home=home)
    q = home / "alignment/audit/quarantine.json"
    q.parent.mkdir(mode=0o700)
    q.write_text(json.dumps(dict(snapshot_sha256=digest, pairs=[["b", "a"]])))
    q.chmod(0o600)
    monkeypatch.setattr(pc, "QUARANTINE_SHA", pc._hash(q))
    a, b, x = list(pc.iter_records(home=home))
    assert a == pc.lookup("a", home=home)
    assert x["source"]["text"] is None
    assert pc.lookup("not-in-index", home=home) is None
    assert a["group_id"] != b["group_id"]
    for record, lang in ((a, "vi"), (b, "en")):
        slot = record["slots"][lang]
        assert (
            slot["reason"] == "semantic_conflict"
            and not slot["targets"]
            and not slot["certified"]
        )
    assert (
        pc.lookup("b", home=home, release=False)["slots"]["en"]["targets"][0]["text"]
        == "source a"
    )
    q.write_text("{}")
    with pytest.raises(ValueError):
        pc.lookup("a", home=home)
    (docs / "w.en.md").write_text("changed")
    with pytest.raises(ValueError):
        pc.lookup("a", home=home, release=False)


def test_excluded_anchor_withholds_dependent_window():
    db = sqlite3.connect(":memory:")
    db.executescript(pc.SCHEMA)
    db.execute("create table windows(block_id,left_block,right_block)")
    db.execute("insert into windows values ('w','a','b')")
    db.execute("insert into edges(passage_id,target_id,block_id) values ('1','2','a')")
    assert pc.exclusion_set(db, [["1", "2"]], "combined") == {"w", "a"}
    with pytest.raises(ValueError):
        pc.exclusion_set(db, [["1", "3"]], "combined")
    db.close()
