"""Conservative structural candidates. Offsets address the exact extracted Unicode text."""

import re

_HEADING = re.compile(
    r"^(?:#{1,6}\s+.+|(?:chapter|lecture|lesson|part|section|volume|preface|foreword|introduction|contents|"
    r"bài (?:giảng|đọc)|chương|phần|lời (?:tựa|mở đầu)|mục lục|quyển|tập)(?:\s+|$).*|"
    r"第[一二三四五六七八九十百零〇0-9]+[讲章节篇卷部课].*|前言|目录|序言|后记|论语)$",
    re.I,
)
_QUESTION = re.compile(
    r"^(?:q(?:uestion)?|student|disciple|hỏi|câu hỏi|đệ tử|học viên|vấn|问|问题|提问|学员|学生|弟子)\s*\d*\s*[:：.、]",
    re.I,
)
_ANSWER = re.compile(
    r"^(?:a(?:nswer)?|master|teacher|đáp|trả lời|sư phụ|giảng|答|回答|师父|师|老师)\s*[:：.、]",
    re.I,
)
_SENTENCE = re.compile(r"[。！？!?]+[’”』」)]*|[.]+[’”\")]*?(?=\s|$)")
_BREAK = re.compile(r"[，,；;、]|\s+")


def _cut(text, start, stop, limit):
    """Use the last available sentence, clause or word boundary, then a hard cap."""
    while stop - start > limit:
        end = start + limit
        for pat in (_SENTENCE, _BREAK):
            cuts = [m.end() for m in pat.finditer(text, start, end) if m.end() > start]
            if cuts:
                end = cuts[-1]
                break
        if text[start:end].strip():
            yield start, end
        start = end
    if text[start:stop].strip():
        yield start, stop


def _verse(lines):
    if (
        len(lines) < 2
        or len(lines) > 24
        or sum(map(len, lines)) > 850
        or any(len(x) > 72 or re.match(r"^[-*•#]|^\d+[.)]", x) for x in lines)
    ):
        return False
    if len(lines) == 2 and max(map(len, lines)) > 36:
        return False
    cjk = any(re.search(r"[\u3400-\u9fff]", x) for x in lines)
    # Narrow PDF columns often contain hard-wrapped prose. Prefer false negatives.
    if not cjk and (
        sum(map(len, lines)) / len(lines) > 44
        or sum(x[0].islower() for x in lines) > len(lines) / 3
    ):
        return False
    return (
        max(map(len, lines)) <= (18 if cjk else 72)
        and sum(x.endswith((".", ":", "：", "?", "？", "。")) for x in lines)
        < len(lines) / 2
    )


def segment(text: str, max_chars: int = 1400) -> list[dict]:
    """Split headings, adjacent question/answer pairs, stanzas and paragraphs.

    Labels are heuristics for review. Preserve indentation and inter-line linebreaks.
    """
    if not isinstance(text, str) or type(max_chars) is not int or max_chars < 1:
        raise ValueError("Expected text and a positive character limit")
    result = []
    title = None
    lines = []
    start = stop = 0
    category = None
    has_answer = False

    def emit():
        if not lines:
            return
        kind = category or ("poem" if _verse(lines) else "prose")
        for a, b in _cut(text, start, stop, max_chars):
            result.append(dict(start=a, end=b, text=text[a:b], kind=kind, title=title))
        lines.clear()

    offset = 0
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip("\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029")
        body = line.strip()
        pos = offset
        offset += len(raw)
        if not body:
            if category != "qa" or has_answer:
                emit()
                category = None
            continue
        heading = len(body) <= 160 and bool(_HEADING.fullmatch(body))
        question = bool(_QUESTION.match(body))
        answer = bool(_ANSWER.match(body))
        if heading or question or (answer and (category != "qa" or has_answer)):
            emit()
            has_answer = False
            if heading:
                category = "heading"
                title = body.lstrip("#").strip()
            else:
                category = "qa"
        if answer:
            has_answer = True
        if not lines:
            start = pos
        lines.append(body)
        stop = pos + len(line)
        if heading:
            emit()
            category = None
    emit()
    return result
