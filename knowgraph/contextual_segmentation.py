"""Role-aware interval partitioning. Source text is never normalized for display."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from contextlib import closing
import json
import re

import numpy as np

from . import (
    contextual_breaks as judge,
    parallel_corpus as pc,
    sentence_align as sa,
    sentence_align_units as su,
    segment,
    annotations as ann,
)
from .parallel_corpus import _check


@dataclass(frozen=True)
class Domain:
    name: str
    heading: str
    closing: str
    example: str
    child: int = 680
    parent: int = 2400
    short: int = 800
    quantile: float = 0.82
    novelty: float = 0.04


STUDY = Domain(
    "study-v1",
    r"^#{1,6}\s|^(?:lecture|chapter|part|bài giảng|chương|đề mục)\s+(?:[0-9ivx]+|one|two|three|thứ)\b|^第[一二三四五六七八九十〇]+[讲章节]",
    r"^(?:thank you(?: all| everyone)?[.!。！]|with (?:best wishes|respect)|sincerely|xin cảm ơn|cảm ơn (?:mọi người|các bạn)|xin chúc|trân trọng|谢谢大家|谢谢各位|祝大家|最后祝|李洪志|Lý Hồng Chí|Li Hongzhi\s*$|(?:19|20)\d\d[年./-])",
    r"^(?:for (?:example|instance)|let me give (?:you )?an example|ví dụ|chẳng hạn|例如|比如|举个例子)",
)


@dataclass(frozen=True)
class EngineeringDomain(Domain):
    fences: bool = True


def _fences(rows, doc):
    """One contiguous atomic run per Markdown fence, including delimiters."""
    intervals = []
    opened = None
    offset = 0
    for line in doc.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if marker:
            token = marker[1]
            if opened is None:
                opened = (offset, token)
            elif token.startswith(opened[1]) and not marker[2].strip():
                intervals.append((opened[0], offset + len(line.rstrip())))
                opened = None
        offset += len(line)
    if opened:
        intervals.append((opened[0], len(doc.rstrip())))
    pos = 0
    for k, (lo, hi) in enumerate(intervals, 1):
        while pos < len(rows) and rows[pos]["end_offset"] <= lo:
            pos += 1
        start = pos
        while pos < len(rows) and rows[pos]["start_offset"] < hi:
            item = rows[pos]
            _check("code_block" not in item, "Atomic units cannot straddle two fences")
            item.update(code_block=k, role="code", tag="code")
            pos += 1
        _check(
            pos > start
            and not doc[lo : rows[start]["start_offset"]].strip()
            and rows[pos - 1]["end_offset"] >= hi,
            "Omitted code fence",
        )


ENGINEERING = EngineeringDomain(
    "engineering-v1",
    r"^(?:#{1,6}\s|(?:requirements?|design|testing|deployment|troubleshooting|references)\b)",
    r"^(?:references|appendix|changelog|revision history)\b",
    r"^(?:example|sample|case study|test case)\b",
    child=540,
    parent=1900,
    short=480,
)


def role(row, domain, near_end):
    text = row["text"]
    if row["kind"] == "verse":
        return "verse"
    if near_end and re.match(domain.closing, text, re.I):
        return "closing"
    if row["kind"] == "heading" or (
        len(text) <= 140 and re.match(domain.heading, text, re.I)
    ):
        return "heading"
    if segment._QUESTION.match(text):
        return "question"
    if segment._ANSWER.match(text):
        return "answer"
    if re.match(domain.example, text, re.I):
        return "example"
    return "prose"


def records(home):
    db, rec, _ = sa._open(home, True)
    docs = {}
    by = defaultdict(list)
    with closing(db):
        registry = {
            r["work_id"]: r["titles"]
            for r in json.loads((pc.DATA / "philosophy/works.json").read_bytes())[
                "works"
            ]
        }
        names = {}
        for w, lng, ch, section in db.execute(
            "select work_id,lang,chapter_id,min(title) from passages group by 1,2,3"
        ):
            title = registry[w].get(lng)
            if not title or not pc.simplified(title):
                title = w
            names[w, lng, ch] = (
                title,
                section if section and pc.simplified(section) else title,
            )
        for entry in db.execute(
            "select * from units order by work_id,lang,start_offset"
        ):
            row = dict(entry)
            w, lng, src = row["work_id"], row["lang"], row["source_sha256"]
            recovered = rec.get((w, lng))
            if src not in docs:
                path = (
                    home / "sentences/recovery" / recovered["source_path"]
                    if recovered
                    else pc.DATA / f"markdown/philosophy/{w}.{lng}.md"
                )
                docs[src] = pc._document(path, src, pc._stamped(path))
            row["text"] = docs[src][row["start_offset"] : row["end_offset"]]
            row["title"], row["section"] = names[w, lng, row["chapter_id"]]
            row.update(
                recovered=bool(recovered),
                provenance=recovered["provenance"] if recovered else "registry",
            )
            by[w, lng].append(row)
        digest = db.execute("select value from meta where key='vectors'").fetchone()[0]
    flat = [r for rows in by.values() for r in rows]
    vectors = {}
    for take in (False, True):
        vectors.update(su.batches(home, [r for r in flat if r["recovered"] == take]))
    fingerprint = sha256()
    for key in sorted(vectors):
        fingerprint.update(key.encode())
        fingerprint.update(vectors[key].astype("<f4", copy=False).tobytes())
    _check(fingerprint.hexdigest() == digest and len(vectors) == len(flat))
    return docs, by, vectors


def prepare(rows, doc, vectors, domain=STUDY):
    """Hard barriers never depend on embedding or local-model estimates."""
    _check(rows and 0 < domain.child <= domain.parent and 0 <= domain.quantile <= 1)
    if getattr(domain, "fences", False):
        _fences(rows, doc)
    signature = Counter()
    sequence = []
    section = ""
    stream = "prose"
    for i, row in enumerate(rows):
        a, b = row["start_offset"], row["end_offset"]
        previous = rows[i - 1] if i else None
        _check(
            0 <= a < b <= len(doc)
            and doc[a:b] == row["text"]
            and pc.simplified(row["text"])
        )
        gap = doc[previous["end_offset"] : a] if previous else ""
        _check(not i or a >= previous["end_offset"])
        hard = (
            not i
            or bool(gap.strip())
            or bool(re.search("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", gap))
            or previous["chapter_id"] != row["chapter_id"]
            or previous["duplicate"] != row["duplicate"]
        )
        near_end = (
            i + 12 >= len(rows)
            or rows[min(len(rows) - 1, i + 12)]["chapter_id"] != row["chapter_id"]
        )
        if row.get("code_block") and hard and previous:
            _check(
                row["code_block"] != previous.get("code_block"),
                "Incomplete fenced block",
            )
        tag = "code" if row.get("code_block") else role(row, domain, near_end)
        if hard:
            stream = "prose"
            section = row.get("section", "")
        if tag == "heading":
            section = row["text"]
        if tag != "prose":
            stream = tag
        elif stream in ("heading", "code"):
            stream = "prose"
        if (
            tag == "prose"
            and row["kind"] in ("question", "answer")
            and stream not in ("question", "answer", "example", "closing")
        ):
            stream = row["kind"]
        row.update(
            tag=tag,
            role=stream,
            barrier=hard,
            stanza=bool(re.search(r"\n\s*\n", gap)),
            heading=section,
        )
        signature[stream] += 1
        if not sequence or stream != sequence[-1]:
            sequence.append(stream)
    # Mean context affinity to the two neighboring sentences on each side.
    # Distinct from sentence length and the nearest individual vector alone.
    n = len(rows)
    if n >= 4:
        matrix = np.stack([vectors[row["unit_id"]] for row in rows])
        pair = matrix[:-1] + matrix[1:]
        across = np.einsum("ij,ij->i", pair[:-2], pair[2:]) / 4
        pair /= np.maximum(np.linalg.norm(pair, axis=1, keepdims=True), 1e-9)
        sims = np.einsum("ij,ij->i", pair[:-2], pair[2:])
        inside = np.einsum("ij,ij->i", matrix[:-1], matrix[1:])
        confidence = np.round((inside[:-2] + inside[2:]) / 2 - sims, 5)
        contrast = np.round((inside[:-2] + inside[2:]) / 2 - across, 5)
        eligible = [
            i
            for i in range(2, n - 1)
            if rows[i]["tag"] == "prose"
            and rows[i]["role"] in ("prose", "answer")
            and not any(
                x["barrier"]
                or x["tag"]
                in ("code", "verse", "heading", "closing", "question", "answer")
                for x in rows[i - 1 : i + 2]
            )
            and not rows[i]["duplicate"]
        ]
        if eligible:
            floor = max(
                domain.novelty,
                float(
                    np.quantile([confidence[i - 2] for i in eligible], domain.quantile)
                ),
            )
            cut = max(
                domain.novelty,
                float(
                    np.quantile([contrast[i - 2] for i in eligible], domain.quantile)
                ),
            )
            for i in eligible:
                score = round(float(confidence[i - 2]), 5)
                rows[i].update(
                    discourse=score,
                    threshold=round(floor, 5),
                    contrast=round(float(contrast[i - 2]), 5),
                    semantic=bool(
                        contrast[i - 2] >= cut
                        and contrast[i - 2] >= max(contrast[max(0, i - 3) : i])
                    ),
                )
    return dict(
        roles=dict(signature),
        transitions=dict(Counter(f"{x}>{y}" for x, y in zip(sequence, sequence[1:]))),
        explicit=dict(Counter(r["tag"] for r in rows)),
        short=rows[-1]["end_offset"] - rows[0]["start_offset"] <= domain.short,
        chapters=len({r["chapter_id"] for r in rows}),
        mixed=len(set(signature) - {"heading", "closing"}) > 1,
        barriers=sum(r["barrier"] for r in rows),
        semantic=sum(bool(r.get("semantic")) for r in rows),
        possible=sum("discourse" in r for r in rows),
    )


def profile(by, docs, vectors):
    return [
        dict(
            work_id=w,
            lang=lng,
            source_sha256=rows[0]["source_sha256"],
            recovered=rows[0]["recovered"],
            **prepare(rows, docs[rows[0]["source_sha256"]], vectors),
        )
        for (w, lng), rows in by.items()
    ]


def samples(by):
    """Choose long, locally ambiguous prose windows. No labels or test probes."""
    prepared = defaultdict(list)
    for (_, lang), rows in by.items():
        if len(rows) < 150:
            continue
        best = []
        for i in range(3, len(rows) - 3):
            row = rows[i]
            if (
                "discourse" not in row
                or abs(row["discourse"] - row["threshold"]) > 0.025
            ):
                continue
            if not all(
                r["tag"] == "prose" and r["role"] == "prose" and not r["barrier"]
                for r in rows[i - 2 : i + 2]
            ):
                continue
            chars = rows[i + 1]["end_offset"] - rows[i - 2]["start_offset"]
            if not (120 <= chars <= 850):
                continue
            best.append(
                (abs(row["discourse"] - row["threshold"]), -chars, row["unit_id"], i)
            )
        if best:
            _, _, uid, i = min(best)
            prepared[lang].append(
                (
                    -len(rows),
                    uid,
                    dict(
                        left=" ".join(x["text"] for x in rows[i - 2 : i]),
                        right=" ".join(x["text"] for x in rows[i : i + 2]),
                    ),
                )
            )
    batches = []
    mapping = {}
    for lang in pc.LANGUAGES:
        pairs = sorted(prepared[lang])[:6]
        for n in range(0, len(pairs), 3):
            group = {}
            for _, uid, item in pairs[n : n + 3]:
                token = "B" + str(len(mapping))
                group[token] = item
                mapping[token] = uid
            batches.append(judge.body(group))
    return batches, mapping


def proposals(root, by, *, run=False):
    passed, controls = judge.controls(root, run=run)
    requests, mapping = samples(by)
    records = judge.execute(root, requests, run=run)
    _check(all(r["state"] == controls[0]["state"] for r in records))
    decisions = {
        mapping[k]: ("break" if k == v else v.lower())
        for r in records
        for k, v in r["result"].items()
    }
    return decisions, dict(
        controls_pass=passed,
        decisions=dict(Counter(decisions.values())),
        model=judge.MODEL,
        prompt=judge.VERSION,
        records=ann._digest(controls + records),
        enforcement="json_schema",
        warnings=[],
        samples=len(decisions),
        state=controls[0]["state"],
        usage={
            k: sum(r["usage"][k] for r in controls + records)
            for k in ("prompt_tokens", "completion_tokens")
        },
    )


def stats(summary):
    return dict(
        editions=len(summary),
        short=sum(p["short"] for p in summary),
        mixed=sum(p["mixed"] for p in summary),
        roles={
            k: sum(k in p["roles"] for p in summary)
            for k in (
                "verse",
                "question",
                "answer",
                "heading",
                "closing",
                "example",
                "prose",
            )
        },
        semantic=sum(p["semantic"] for p in summary),
        possible=sum(p["possible"] for p in summary),
    )


if __name__ == "__main__":
    import os

    judge.local_only()
    os.umask(0o077)
    root = pc._root(None)
    docs, by, vectors = records(root)
    summary = profile(by, docs, vectors)
    print(stats(summary), flush=True)
    decisions, provenance = proposals(root, by, run=True)
    print(provenance, flush=True)


def _length(rows):
    return rows[-1]["end_offset"] - rows[0]["start_offset"] if rows else 0


def _pieces(rows, profile, limits, decisions, *, parent):
    cap, scale = limits
    piece = []
    reason = "document"
    for row in rows:
        role = row["tag"]
        previous = piece[-1] if piece else None
        transition = previous and row["role"] != previous["role"]
        decision = decisions.get(row["unit_id"])
        change = profile == "hybrid" and (
            decision == "break" or (row.get("semantic") and decision != "keep")
        )
        cut = None
        if piece:
            n = _length(piece)
            has_body = any(r["tag"] != "heading" for r in piece)
            if row["barrier"]:
                cut = "source_barrier"
            elif row.get("code_block") != previous.get("code_block"):
                cut = "code"
            elif row.get("code_block"):
                pass
            elif role == "heading" and has_body:
                cut = "heading"
            elif role == "question" and has_body:
                cut = "question"
            elif role == "answer" and previous["role"] not in ("question", "heading"):
                cut = "answer"
            elif role == "closing" and previous["role"] != "closing":
                cut = "closing"
            elif transition and "verse" in (previous["role"], row["role"]) and has_body:
                cut = "verse"
            elif row["stanza"] and role == "verse":
                cut = "stanza"
            elif row["end_offset"] - piece[0]["start_offset"] > cap:
                cut = "length"
            elif change and n >= int((500 if parent else 120) * scale):
                cut = "local_break" if decision == "break" else "semantic"
            elif role == "example" and n >= int((650 if parent else 210) * scale):
                cut = "example"
            elif row["stanza"] and n >= cap * 0.55:
                cut = "paragraph"
        if cut:
            yield piece, reason
            piece = []
            reason = cut
        piece.append(row)
    if piece:
        yield piece, reason


def partition(rows, profile="hybrid", domain=STUDY, decisions=None):
    """Partition without extending an interval across a source or chapter barrier."""
    _check(profile in ("structure", "hybrid"))
    decisions = decisions or {}
    scale = 0.48 if rows[0]["lang"] == "zh-Hans" else 1.0
    if _length(rows) <= domain.short * scale and not any(
        r["barrier"] for r in rows[1:]
    ):
        yield rows, "short", [(rows, "short")]
        return
    for parent, why in _pieces(
        rows, profile, (int(domain.parent * scale), scale), decisions, parent=True
    ):
        children = list(
            _pieces(
                parent,
                profile,
                (int(domain.child * scale), scale),
                decisions,
                parent=False,
            )
        )
        children[0] = (children[0][0], why)
        yield parent, why, children


def segment_units(rows, doc, vectors, domain=STUDY, profile="hybrid"):
    """Reusable offline entry point with source-specific atomic units and normalized vectors."""
    rows = [dict(r) for r in rows]
    prepare(rows, doc, vectors, domain)
    return list(partition(rows, profile, domain))
