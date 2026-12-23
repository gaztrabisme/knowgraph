"""Exact extract coverage, independent of chapter or language."""

import pytest
from knowgraph.segment import segment


def check(text, limit=1400):
    spans = segment(text, limit)
    cursor = 0
    for row in spans:
        start, end = row["start"], row["end"]
        assert cursor <= start < end <= len(text)
        assert not text[cursor:start].strip()
        assert row["text"] == text[start:end] and end - start <= limit
        cursor = end
    assert not text[cursor:].strip()
    return spans


@pytest.mark.parametrize(
    ("heading", "q", "a"),
    [
        ("# Test", "Q: Question?", "A: Yes."),
        ("Bài giảng thứ nhất", "Hỏi: Một?", "Đáp: Một."),
        ("第一讲", "问：一？", "答：一。"),
        ("Lecture One", "Disciple: Why?", "Master: Read."),
    ],
)
def test_qa(heading, q, a):
    source = heading + "\r\n" + q + "\r\n\r\n" + a + "\r\n" + q + "\r\n" + a
    rows = check(source)
    assert [r["kind"] for r in rows] == ["heading", "qa", "qa"]
    assert (
        rows[1]["text"] == q + "\r\n\r\n" + a and rows[2]["title"] == rows[0]["title"]
    )


def test_stanzas_and_paragraph():
    rows = check("  Line 1\n    Line 2\n\n  一二三\n   四五六\n\nA paragraph.\n")
    assert [r["kind"] for r in rows] == ["poem", "poem", "prose"]
    assert rows[0]["text"] == "  Line 1\n    Line 2"


def test_sentence_and_hard_caps():
    assert check("One. Two more sentences.", 10)[0]["text"] == "One."
    assert check("一二三。四五六。", 6)[0]["text"] == "一二三。"
    assert len(check("A" * 4500)) == 4
    assert check("   \r\n\t") == []
    check("hello\r\n🌾⚡e\u0301\u2028x\u2029y", 1)
    with pytest.raises(ValueError):
        segment("text", 0)


def test_student_and_narrow_columns():
    assert [s["kind"] for s in check("学生：问题？\n答：可以。")] == ["qa"]
    assert all(
        s["kind"] == "prose"
        for s in check(
            "A few lines of narrowly wrapped ordinary prose in a source PDF.\n" * 24
        )
    )
