"""Synthetic checks only. No private work, local model or network needed."""

from dataclasses import replace
from hashlib import sha256
import sqlite3

import numpy as np
import pytest

from knowgraph import contextual as ctx, contextual_index as idx
from knowgraph import contextual_breaks as judge, contextual_segmentation as seg


def make(parts, *, join="\n", lang="en"):
    doc = join.join(parts)
    ids = [str(i) for i in range(len(parts))]
    rows = []
    a = 0
    for text, uid in zip(parts, ids, strict=True):
        rows.append(
            dict(
                text=text,
                unit_id=uid,
                start_offset=a,
                end_offset=a + len(text),
                kind="sentence",
                lang=lang,
                duplicate=0,
                chapter_id="1",
                work_id="demo",
                edition="fixture",
                source_sha256=sha256(doc.encode()).hexdigest(),
                title="Title",
                section="Section",
                recovered=False,
                provenance="registry",
            )
        )
        a += len(text) + len(join)
    vectors = {k: np.array([1.0, 0.0], dtype=np.float32) for k in ids}
    return doc, rows, vectors


def test_domain_reuse_engineering():
    doc, rows, vectors = make(
        [
            "Requirements",
            "A request must fit.",
            "Design",
            "Queue a request.",
            "Testing",
            "Test case 1.",
            "References",
            "Prior decisions.",
        ]
    )
    domain = replace(seg.ENGINEERING, short=0)
    parts = seg.segment_units(rows, doc, vectors, domain)
    assert [reason for _, reason, _ in parts] == [
        "document",
        "heading",
        "heading",
        "closing",
    ]
    assert parts[2][0][1]["role"] == "example"
    assert [u["text"] for p, _, _ in parts for u in p] == [r["text"] for r in rows]
    assert all("tag" not in r for r in rows)


def test_qa_examples_closing_and_source_boundaries():
    doc, rows, vectors = make(
        [
            "Hỏi: Điều gì?",
            "Đáp: Một câu trả lời.",
            "Ví dụ, màu lam.",
            "Hỏi: Khi nào?",
            "Đáp: Hôm qua.",
            "Xin cảm ơn.",
        ],
        lang="vi",
    )
    profile = seg.prepare(rows, doc, vectors)
    assert profile["short"] and profile["mixed"]
    assert profile["transitions"]["question>answer"] == 2
    assert list(seg.partition(rows))[0][1] == "short"
    parts = list(seg.partition(rows, domain=replace(seg.STUDY, short=0)))
    assert [r for _, r, _ in parts] == ["document", "question", "closing"]
    assert idx._span(parts[0][0], "document", "hybrid", "child")["role"] == "qa"
    rows[3]["chapter_id"] = "second"
    seg.prepare(rows, doc, vectors)
    assert [why for _, why, _ in seg.partition(rows)] == [
        "document",
        "source_barrier",
        "source_barrier",
        "closing",
    ]


def test_stanzas_and_hard_edges():
    doc, rows, vectors = make(["Line one", "Line two", "Final line"], join="\n\n")
    for row in rows:
        row["kind"] = "verse"
    parts = seg.segment_units(rows, doc, vectors, replace(seg.STUDY, short=0))
    assert [r for _, r, _ in parts] == ["document", "stanza", "stanza"]
    for gap in ["\nWITHHELD\n", "\n\x0b\n", "\n"]:
        doc, rows, vectors = make(["left", "right"], join=gap)
        rows[1]["duplicate"] = int(gap == "\n")
        assert len(seg.segment_units(rows, doc, vectors)) == 2
    rows[1]["text"] = "incorrect"
    with pytest.raises(ValueError):
        seg.segment_units(rows, doc, vectors)


def test_peak_and_local_decisions_only_change_hybrid():
    doc, rows, vectors = make(
        ["Test " + str(i) + "." + " Additional text." * 4 for i in range(6)]
    )
    for uid in ("3", "4", "5"):
        vectors[uid] = np.array([0.0, 1.0], dtype=np.float32)
    domain = replace(seg.STUDY, short=0)
    summary = seg.prepare(rows, doc, vectors, domain)
    assert summary["semantic"] == 1 and rows[3]["semantic"]

    def cuts(profile, decisions=None):
        result = list(seg.partition(rows, profile, domain, decisions))
        return [why for _, _, children in result for _, why in children]

    assert cuts("structure", {"2": "break"}) == ["document"]
    assert cuts("hybrid") == ["document", "semantic"]
    assert cuts("hybrid", {"3": "keep"}) == ["document"]
    assert cuts("hybrid", {"2": "break", "3": "keep"}) == ["document", "local_break"]


def test_boundary_schema_fails_closed():
    request = judge.body({"B1": {"left": "One", "right": "Two"}})
    record = dict(
        model=judge.MODEL,
        version=judge.VERSION,
        request_sha256=judge.ann._digest(request),
        warnings=[],
        enforcement="json_schema",
        finish="stop",
        result={"B1": "B1"},
    )
    assert judge.validate(record, request) == record["result"]
    for changes in [
        dict(result={"B1": "B2"}),
        dict(result={"B1": "edited text"}),
        dict(result={}),
        dict(warnings=["schema"]),
        dict(request_sha256="stale"),
        dict(finish="length"),
    ]:
        with pytest.raises(ValueError):
            judge.validate(record | changes, request)


def test_rehydration_private_source_and_stale_guard(tmp_path, monkeypatch):
    doc, rows, vectors = make(["Question?", "Answer."], join="\r\n")
    seg.prepare(rows, doc, vectors)
    row = idx._span(rows, "short", "structure", "child")
    row.update(unit_ids='["0","1"]', ordinal=1)
    monkeypatch.setattr(ctx.pc, "DATA", tmp_path)
    path = tmp_path / "markdown/philosophy/demo.en.md"
    path.parent.mkdir(parents=True)
    path.write_bytes(doc.encode())
    result = ctx._hydrate(row, tmp_path, {})
    assert (
        result["text"] == doc
        and result["verified"]
        and result["collection"] == "study_partner"
    )
    assert result["passage_id"].startswith("ctx-s-")
    path.write_bytes(doc.replace("Answer", "edited").encode())
    with pytest.raises(ValueError):
        ctx._hydrate(row, tmp_path, {})
    assert not ctx.available(home=tmp_path)
    with pytest.raises(ValueError):
        ctx.read_chunk("test", home=tmp_path, collection="other")
    assert ctx.search("example", home=tmp_path, language="zh-Hant") == []


def test_dense_filters_ties_and_invalid():
    q = np.zeros(ctx.store.DIM, dtype=np.float32)
    q[0] = 1
    matrix = (
        np.stack([q] * 4),
        list("dcba"),
        np.array(["en", "vi", "vi", "vi"]),
        np.array(["w", "w", "x", "w"]),
        np.array([False, False, False, True]),
    )
    assert ctx._dense(matrix, q, "vi", "w", False, 1) == ["c"]
    assert ctx._dense(matrix, q, "vi", "w", True, 1) == ["a"]
    assert not ctx._dense(matrix, q, "en", "x", True, 1)
    with pytest.raises(ValueError):
        ctx._dense(matrix, q * 0, None, None, True, 40)


def test_lexical_partition_and_language_filter():
    db = sqlite3.connect(":memory:")
    try:
        for name in idx.tables("hybrid"):
            db.execute(
                f"CREATE VIRTUAL TABLE {name} USING fts5(pid UNINDEXED,work UNINDEXED,lang UNINDEXED,tokens,tokenize='unicode61 remove_diacritics 0')"
            )
            db.executemany(
                f"INSERT INTO {name} VALUES (?,?,?,?)",
                [
                    ("a", "w", "vi", "quả"),
                    ("b", "w", "en", "quả"),
                    ("c", "x", "vi", "qua"),
                ],
            )
        db.execute("INSERT INTO terms_hybrid VALUES ('d','w','vi','quả')")
        assert ctx._lexical(db, "quả", "vi", "w", "hybrid", False, 40) == ["a"]
        assert ctx._lexical(db, "quả", "vi", "w", "hybrid", True, 40) == ["a", "d"]
        assert ctx._lexical(db, "qua", "vi", None, "hybrid", True, 40) == ["c"]
    finally:
        db.close()


@pytest.mark.parametrize("fence", ["~~~", "````"])
def test_engineering_fences_overrule_length_or_instruction_cues(fence):
    doc, rows, vectors = make(
        [
            "Design",
            "Queue requests.",
            fence + "txt",
            "Q: inside fence",
            "Testing",
            "Example text.",
            "```" if len(fence) == 4 else "~~",
            "A: code",
            fence,
            "Outside code.",
        ]
    )
    domain = replace(seg.ENGINEERING, short=0, parent=35, child=19)
    parts = seg.segment_units(rows, doc, vectors, domain=domain)
    assert [p[0]["tag"] for p, _, _ in parts] == ["heading", "code", "prose"]
    code, why, children = parts[1]
    assert why == "code" and len(children) == 1
    assert all(row["tag"] == "code" for row in code)
    assert code[0]["text"] == fence + "txt" and code[-1]["text"] == fence
    rows[5]["chapter_id"] = "2"
    with pytest.raises(ValueError, match="Incomplete fenced block"):
        seg.segment_units(rows, doc, vectors, domain=domain)


def test_expanded_exchange_includes_question_and_excludes_next():
    doc, rows, _ = make(
        [
            "Q: Why?",
            "A: Because.",
            "Another reason.",
            "Q: When?",
            "A: Today.",
            "Thank you!",
        ]
    )
    groups = ctx.groups.windows(rows, doc)
    assert [doc[a:b] for a, b, _ in groups] == [
        "Q: Why?\nA: Because.\nAnother reason.",
        "Q: When?\nA: Today.",
    ]
    rows[1]["duplicate"] = 1
    assert ctx.groups.windows(rows, doc)[0] == (0, len("Q: Why?"), "qa")


def test_verse_section_can_span_stanzas_but_not_omission():
    doc, rows, _ = make(["Title", "Line A", "Line B", "Line C"], join="\n\n")
    for r in rows:
        r["kind"] = "verse"
    rows[0]["kind"] = "heading"
    assert ctx.groups.windows(rows, doc) == ((0, len(doc), "verse"),)
    groups = ctx.groups.windows(rows[:2] + rows[3:], doc)
    assert groups == (
        (0, rows[1]["end_offset"], "verse"),
        (rows[3]["start_offset"], len(doc), "verse"),
    )


@pytest.mark.parametrize(
    "q,a",
    [
        ("Hỏi: Sao?", "Đáp: Vì vậy."),
        ("问：为何？", "答：如此。"),
        ("Q: Which?", "A: This."),
    ],
)
def test_group_question_and_answer_are_exact_marked_ranges(q, a):
    doc, rows, _ = make([q, "And then?", a, "Further reply.", "Q: Later?"])
    groups = ctx.groups.windows(rows, doc)
    marks = ctx.groups.markers(rows, doc, groups)
    assert set(marks) == {0}
    m = marks[0]
    assert doc[m["question_start"] : m["question_end"]] == q + "\nAnd then?"
    assert doc[m["answer_start"] : m["answer_end"]] == a + "\nFurther reply."
