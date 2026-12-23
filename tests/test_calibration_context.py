"""Synthetic, offline original-paragraph and edition checks."""

from hashlib import sha256

from bs4 import BeautifulSoup
import pytest

from knowgraph import calibration_context as cc


def ranges(html, doc, needle, chapter=None):
    a = doc.index(needle)
    return cc.html_intervals(
        BeautifulSoup(html, "html.parser"),
        doc,
        chapter or (0, len(doc)),
        a,
        a + len(needle),
    )


def values(doc, spans):
    return [doc[a:b] if p else None for p in spans for a, b in [p or (None, None)]]


def test_soft_wraps_keep_all_text_and_codepoint_offsets():
    raw = "Header\nHỏi: Thật sao?\nSư phụ: Đây là\nđoạn đầu. Đây là phần cuối.\nTiếp theo."
    html = "<p>Hỏi: Thật sao?</p><p>Sư phụ: Đây là đoạn đầu. Đây là phần cuối.</p><p>Tiếp theo.</p>"
    needle = "đoạn đầu. Đây là phần cuối."
    spans, notes = ranges(html, raw, needle)
    assert notes == 0
    assert values(raw, spans) == [
        "Hỏi: Thật sao?",
        "Sư phụ: Đây là\nđoạn đầu. Đây là phần cuối.",
        "Tiếp theo.",
    ]
    assert [cc._span(raw, p)["kind"] for p in spans] == ["question", "answer", "prose"]
    start = raw.index(needle) - spans[1][0]
    assert cc._span(raw, spans[1])["text"][start : start + len(needle)] == needle


def test_one_omitted_superscript_anchor_and_no_other_rewrite():
    raw = "First.\nA short sentence.\nAnother source sentence."
    html = "<p>First.</p><p>A short sentence.</p><p>Another source<sup><a>9</a></sup> sentence.</p>"
    spans, removed = ranges(html, raw, "A short")
    assert removed == 1
    assert values(raw, spans) == raw.splitlines()
    for changed in ("9", "<sup>9</sup>", "<sup><a>word</a></sup>"):
        with pytest.raises(ValueError):
            ranges(html.replace("<sup><a>9</a></sup>", changed), raw, "A short")


def test_no_adjacent_invention_and_no_cross_chapter():
    doc = "First.\nSecond."
    assert values(doc, ranges("<p>First.</p><p>Second.</p>", doc, "First.")[0]) == [
        None,
        "First.",
        "Second.",
    ]
    assert values(doc, ranges("<p>First.</p><p>Second.</p>", doc, "Second.")[0]) == [
        "First.",
        "Second.",
        None,
    ]
    spans, _ = ranges("<p>Second.</p>", doc, "Second.", (7, len(doc)))
    assert values(doc, spans) == [None, "Second.", None]
    with pytest.raises(ValueError):
        ranges("<p>First.</p><p>Second.</p>", doc, "Second.", (7, len(doc)))
    with pytest.raises(ValueError):
        ranges("<p>First.</p><p>Second.</p>", "First. Unexpected. Second.", "First.")
    with pytest.raises(ValueError):
        ranges("<p>Repeat.</p><p>Repeat.</p>", "Repeat. Repeat.", "Repeat.")
    with pytest.raises(ValueError):
        ranges("<p>Repeat.</p>", "Repeat. Repeat.", "Repeat.")


def test_script_gate_and_private_offsets():
    assert cc.clean("A safe English sentence.")
    assert cc.clean("Một câu tiếng Việt.")
    for text in ("", "中", "傳", "a\x00b", "Invalid\ufffd", "\U00020000"):
        with pytest.raises(ValueError):
            cc._span(text, (0, len(text)))
    with pytest.raises(ValueError):
        cc._span("A sample", (-1, 4))


def test_signed_and_lecture_structural_lines():
    text = "Tựa đề\nChào bạn!\nĐây là bản đầy đủ.\nChúc may mắn!\nTác giả\nNgày ký"
    x = text.index("Đây")
    assert (
        values(text, cc.markdown_intervals(text, "signed", x, x + 3))
        == text.splitlines()[1:4]
    )
    with pytest.raises(ValueError):
        cc.markdown_intervals(text, "signed", 0, 3)
    lines = [
        "Tên bài",
        "Người nói",
        "Ngày",
        "Hỏi: Hôm nay học gì?",
        "Sư phụ: Chúng ta học",
        "2",
        "cách làm. (",
        "Vỗ tay",
        ")",
        "Hỏi: Làm thế nào?",
    ]
    text = "\n".join(lines)
    x = text.index("cách")
    result = cc.markdown_intervals(text, "lecture", x, x + 4)
    assert values(text, result) == [lines[3], "\n".join(lines[4:9]), lines[9]]
    assert [cc._span(text, p)["kind"] for p in result] == [
        "question",
        "answer",
        "question",
    ]


def test_verse_stays_on_its_line_and_empty_neighbors_stay_empty():
    text = "Title\nFirst line\nFollowing line\nThird line"
    x = text.index("Following")
    assert (
        values(text, cc.markdown_intervals(text, "meaning", x, x + 4))
        == text.splitlines()[1:]
    )
    x = text.index("Third")
    assert cc.markdown_intervals(text, "meaning", x, x + 3)[2] is None
    with pytest.raises(ValueError):
        cc.markdown_intervals(text, "unknown", x, x + 3)


def test_archive_chapter_requires_all_three_locator_proofs(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    stage = home / "work/cache/downloads"
    data = home / "acquisition/blobs"
    stage.mkdir(parents=True)
    data.mkdir(parents=True)
    monkeypatch.setattr(cc.origin, "ARCHIVE", home / "work")
    index = "https://en.falundafa.org/index.html"
    child = "https://en.minghui.org/section.html"
    raw = f'<a href="{child}">Chapter</a>'.encode()
    body = b"<p>One exact sentence.</p>"
    (stage / "source.html").write_bytes(raw)
    (data / "chapter.html").write_bytes(body)
    plan = dict(
        source_url=index, source_item_id="id", language="en", source_pages=[child]
    )
    choice = dict(
        url=index,
        status="cached",
        path="work/cache/downloads/source.html",
        sha256=sha256(raw).hexdigest(),
    )
    sources = {
        "id": dict(id="id", chosen_source=index, language="en", sources=[choice])
    }
    row = dict(
        parent_url=index,
        status="ok",
        lang="en",
        work_id="id",
        format="html",
        path="blobs/chapter.html",
        sha256=sha256(body).hexdigest(),
    )
    _, url, _, kind = cc.publication(home, plan, sources, {child: row}, "One exact")
    assert url == child and kind == "chapter_link"
    with pytest.raises(ValueError):
        cc.publication(
            home, dict(plan, source_pages=[]), sources, {child: row}, "One exact"
        )
    for patch in (
        dict(parent_url="other"),
        dict(work_id="other"),
        dict(sha256="0" * 64),
        dict(lang="vi"),
    ):
        with pytest.raises(ValueError):
            cc.publication(
                home, plan, sources, {child: dict(row, **patch)}, "One exact"
            )


def test_url_scope():
    assert cc.publisher_url("https://vi.falundafa.org/a", "vi")
    for bad in (
        "http://vi.falundafa.org/a",
        "https://en.falundafa.org/a",
        "https://vi.falundafa.org.invalid/a",
        "https://name@vi.falundafa.org/a",
        "https://vi.falundafa.org/a#name",
        "https://vi.falundafa.org/a?test",
    ):
        assert not cc.publisher_url(bad, "vi")
