"""Read-time exchange or verse sections, independent of search partitions."""

from bisect import bisect_right
from contextlib import closing
from functools import lru_cache
import re
import sqlite3

from . import (
    contextual_segmentation as seg,
    parallel_corpus as pc,
    sentence_align as sa,
)


def windows(rows, document):
    """Group adjacent units only inside a verified source run.

    A verse section can contain several poems. Never infer a particular
    poem title or claim that a fragment has an unobserved start or end.
    """
    spans = []
    heading = None
    previous = None
    group = None
    for i, row in enumerate(rows):
        a, b = row["start_offset"], row["end_offset"]
        pc._check(0 <= a < b <= len(document))
        text = document[a:b]
        if previous is not None:
            end = previous["end_offset"]
            pc._check(a >= end)
            gap = document[end:a]
            if (
                gap.strip()
                or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", gap)
                or any(
                    previous[k] != row[k]
                    for k in ("chapter_id", "duplicate", "source_sha256")
                )
            ):
                group = None
                heading = None
        kind = row["kind"]
        previous = row
        if kind == "heading":
            group = None
            heading = a
            continue
        start = heading if heading is not None else a
        heading = None
        if kind == "verse":
            if not group or group[2] != "verse":
                group = [start, b, "verse"]
                spans.append(group)
            else:
                group[1] = b
            continue
        if seg.segment._QUESTION.match(text):
            group = [start, b, "qa"]
            spans.append(group)
        elif group and group[2] == "qa":
            marker = seg.role(
                dict(kind=kind, text=text), seg.STUDY, i + 12 >= len(rows)
            )
            if marker in ("heading", "closing"):
                group = None
            else:
                group[1] = b
        else:
            group = None

    return tuple(tuple(g) for g in spans)


def markers(rows, document, groups):
    """Optional explicit speaker ranges. A change in typography alone is insufficient."""
    marks = {}
    cursor = 0
    for lo, hi, kind in groups:
        if kind != "qa":
            continue
        question = answer = last = None
        while cursor < len(rows) and rows[cursor]["start_offset"] < hi:
            row = rows[cursor]
            cursor += 1
            a, b = row["start_offset"], row["end_offset"]
            if a < lo:
                continue
            text = document[a:b]
            if seg.segment._QUESTION.match(text):
                question = a
            elif question is not None and seg.segment._ANSWER.match(text):
                answer = a
                break
            last = b
        if (
            question is not None
            and answer is not None
            and lo <= question < last <= answer < hi
        ):
            marks[lo] = dict(
                question_start=question,
                question_end=last,
                answer_start=answer,
                answer_end=hi,
            )
    return marks


@lru_cache(128)
def _index(path, stamp, digest, chapter, work, lang, source, source_stamp):
    doc = pc._document(source, digest, source_stamp)
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.row_factory = sqlite3.Row
        rows = list(
            db.execute(
                "select * from units where work_id=? and lang=? and source_sha256=? and chapter_id=? order by start_offset",
                (work, lang, digest, chapter),
            )
        )
    pc._check(pc._stamped(path) == stamp)
    groups = windows(rows, doc)
    return tuple(x[0] for x in groups), groups, markers(rows, doc, groups)


def expand(hit, root, recovery):
    work, lang, digest = hit["work_id"], hit["lang"], hit["source_sha256"]
    source = pc.DATA / f"markdown/philosophy/{work}.{lang}.md"
    if hit["recovered"]:
        source = root / "sentences/recovery" / recovery[work, lang]["source_path"]
    db = root / "sentences/alignment.sqlite"
    stamp = pc._stamped(db)
    pc._check(pc._digest(db, stamp) == sa.SNAPSHOT)
    source_stamp = pc._stamped(source)
    doc = pc._document(source, digest, source_stamp)
    starts, items, marks = _index(
        db, stamp, digest, hit["chapter_id"], work, lang, source, source_stamp
    )
    a, b = hit["start_offset"], hit["end_offset"]
    pc._check(doc[a:b] == hit["text"])
    index = bisect_right(starts, a) - 1
    if index < 0:
        return None
    lo, hi, kind = items[index]
    if not (lo <= a < b <= hi) or (lo == a and hi == b):
        return None
    text = doc[lo:hi]
    if not pc.simplified(text):
        return None
    keep = (
        "work_id",
        "lang",
        "edition",
        "chapter_id",
        "title",
        "section",
        "collection",
        "source_sha256",
        "provenance",
        "recovered",
    )
    return dict(
        {k: hit[k] for k in keep},
        **marks.get(lo, {}),
        group_kind=kind,
        start_offset=lo,
        end_offset=hi,
        text=text,
        passage_id=pc._id("ctx-group", "v1", [digest, lo, hi]),
        verified=True,
    )
