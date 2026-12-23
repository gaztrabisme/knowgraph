"""Verified original-language paragraph context for the twelve English/Vietnamese cards."""

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from . import alignment as origin, annotations as ann, calibration_sample as sample
from . import (
    edition_recovery as recovery,
    parallel_corpus as pc,
    sentence_align as sa,
    segment,
)

CONTEXT_SHA256 = "28befd2cad5cc437fa1e9871f21b1e99eedc75cb3dfdb53c40e6ef1d2592c6eb"
HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")


def require(ok):
    if not ok:
        raise ValueError("Missing, ambiguous or changed original context")


def compact(s):
    return "".join(s.split())


def clean(text):
    return (
        bool(text.strip())
        and not HAN.search(text)
        and pc.simplified(text)
        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]", text)
    )


def publisher_url(url, lang):
    allowed = {
        "en": {"en.minghui.org", "en.falundafa.org"},
        "vi": {"vn.minghui.org", "vi.falundafa.org"},
    }
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.netloc in allowed.get(lang, set())
        and not parsed.fragment
        and not parsed.query
    )


def kind(text):
    if segment._QUESTION.match(text):
        return "question"
    if segment._ANSWER.match(text):
        return "answer"
    return "prose"


def _span(text, bounds, style=None):
    if bounds is None:
        return None
    a, b = bounds
    require(0 <= a < b <= len(text))
    literal = text[a:b]
    require(clean(literal))
    return dict(start_offset=a, end_offset=b, text=literal, kind=style or kind(literal))


def _range(spans, index):
    return tuple(
        spans[i] if 0 <= i < len(spans) else None for i in (index - 1, index, index + 1)
    )


def html_intervals(soup, text, chapter, start, end):
    """Project three consecutive publisher paragraphs into the literal edition.

    Ignore whitespace in matching only. A linked superscript footnote absent
    from the source text may be dropped from the HTML comparison key only.
    """
    lo, hi = chapter
    require(0 <= lo <= start < end <= hi <= len(text))
    positions = [p for p in range(lo, hi) if not text[p].isspace()]
    normalized = "".join(text[p] for p in positions)
    needle = compact(text[start:end])
    require(needle)
    paragraphs = [p for p in soup.find_all("p") if p.get_text().strip()]
    indices = [i for i, p in enumerate(paragraphs) if needle in compact(p.get_text())]
    require(len(indices) == 1)
    spans = []
    removed = 0
    for node in _range(paragraphs, indices[0]):
        if node is None:
            spans.append(None)
            continue
        key = compact(node.get_text())
        if key not in normalized:
            for note in node.select("sup"):
                link = note.find("a")
                if (
                    link
                    and compact(note.get_text()).isdigit()
                    and compact(note.get_text()) == compact(link.get_text())
                ):
                    note.decompose()
                    removed += 1
            key = compact(node.get_text())
        require(key and normalized.count(key) == 1)
        at = normalized.index(key)
        spans.append((positions[at], positions[at + len(key) - 1] + 1))
    validate(text, chapter, spans, start, end)
    return spans, removed


def validate(text, chapter, spans, start, end):
    before, focus, after = spans
    lo, hi = chapter
    require(lo <= focus[0] <= start < end <= focus[1] <= hi)
    if before:
        require(
            lo <= before[0] < before[1] <= focus[0]
            and not text[before[1] : focus[0]].strip()
        )
    if after:
        require(
            focus[1] <= after[0] < after[1] <= hi
            and not text[focus[1] : after[0]].strip()
        )


def markdown_intervals(text, mode, start, end):
    """Respect attested title/signatures, turns, notes and parenthetical fragments."""
    require(mode in ("lecture", "signed", "meaning", "anthology_meaning"))
    lines = text.splitlines(keepends=True)
    verse = mode in ("meaning", "anthology_meaning")
    first = 3 if mode == "lecture" else 1
    stop = len(lines) - 2 if mode == "signed" else len(lines)
    spans = []
    cursor = 0
    depth = 0
    previous = ""
    for i, raw in enumerate(lines):
        x = cursor + len(raw) - len(raw.lstrip())
        y = cursor + len(raw.rstrip())
        cursor += len(raw)
        if not first <= i < stop or x >= y:
            continue
        line = text[x:y]
        # May Markdown inserts hard breaks around superscript numbers and
        # within italic stage directions. Preserve these in their parent span.
        new = (
            not spans
            or verse
            or (
                depth == 0
                and not line.isdigit()
                and not previous.isdigit()
                and (
                    kind(line) != "prose"
                    or (
                        line[0].isupper()
                        and previous.endswith((".", "?", "!", ")", "…", "”", "’", ":"))
                    )
                )
            )
        )
        if new:
            spans.append((x, y))
        else:
            spans[-1] = (spans[-1][0], y)
        depth = max(0, depth + line.count("(") - line.count(")"))
        previous = line
    selected = [i for i, (a, b) in enumerate(spans) if a <= start < end <= b]
    require(len(selected) == 1)
    result = _range(spans, selected[0])
    validate(text, (0, len(text)), result, start, end)
    return result


def publication(home, plan, stage, manifest, literal):
    """Resolve one exact HTML page, with both link and archive proof for a child."""
    url = plan["source_url"]
    item = stage[plan["source_item_id"]]
    require(
        urlsplit(url).scheme == "https"
        and item["language"] == plan["language"]
        and item["chosen_source"] == url
    )
    (source,) = [
        r
        for r in item["sources"]
        if r["url"] == url and r["status"] in ("downloaded", "cached")
    ]
    path = origin.ARCHIVE.parent / source["path"]
    require(path.resolve().is_relative_to(origin.ARCHIVE / "cache/downloads"))
    content = origin.pinned(path, source["sha256"])
    page = BeautifulSoup(content, "html.parser")
    key = compact(literal)
    if key in compact(page.get_text()):
        return page, url, source["sha256"], "direct"
    links = {
        urljoin(url, tag["href"]).split("#")[0] for tag in page.find_all("a", href=True)
    }
    matches = []
    for link in sorted(links & set(plan["source_pages"])):
        r = manifest.get(link)
        if not r or not (
            r["parent_url"] == url
            and r["status"] == "ok"
            and r["lang"] == item["language"]
            and r["work_id"] == item["id"]
            and r["format"] == "html"
        ):
            continue
        require(
            urlsplit(link).scheme == "https"
            and (
                urlsplit(link).hostname == urlsplit(url).hostname
                or (urlsplit(url).hostname, urlsplit(link).hostname)
                == ("en.falundafa.org", "en.minghui.org")
            )
        )
        path = home / "acquisition" / r["path"]
        require(path.resolve().is_relative_to(home / "acquisition/blobs"))
        child = BeautifulSoup(origin.pinned(path, r["sha256"]), "html.parser")
        if key in compact(child.get_text()):
            matches.append((child, link, r["sha256"], "chapter_link"))
    require(len(matches) == 1)
    return matches[0]


def _side(
    home, db, recovered, blocked, unit, literal, registry, plans, stage, manifest
):
    lang = unit["lang"]
    w = unit["work_id"]
    ch = unit["chapter_id"]
    x, y = unit["start_offset"], unit["end_offset"]
    require(lang in ("en", "vi") and clean(literal))
    (entry,) = sa._read(
        home, db, recovered, blocked, pid=unit["unit_id"], unit_only=True
    )
    current = entry["source"]
    require(
        current["text"] == literal
        and unit == {key: current[key] for key in sample.FIELDS}
    )
    title = registry[w]["titles"][lang]
    source_meta = registry[w]["languages"][lang]
    require(clean(title) and clean(unit["edition"]) and lang in ("en", "vi"))
    bounds = db.execute(
        "select min(start_offset),max(end_offset),min(title),count(distinct title) from passages where work_id=? and lang=? and chapter_id=? and source_sha256=?",
        (w, lang, ch, unit["source_sha256"]),
    ).fetchone()
    lo, hi, section, count = bounds
    require(0 <= lo <= x < y <= hi)
    info = dict(unit)
    info.update(title=title, turn=unit["kind"])
    if unit["recovered"]:
        row = recovered[w, lang]
        proof = row["evidence"]
        require(
            row["provenance"] == "may_markdown"
            and lang == "vi"
            and title == proof["title"]
        )
        path = recovery.MAY / proof["raw_path"]
        require(path.resolve().is_relative_to(recovery.MAY / "teachings/vi/jingwen"))
        body, extent = recovery.writing(
            origin.pinned(path, proof["raw_sha256"]), title, row["url"], proof["year"]
        )
        require(
            sha256(body.encode()).hexdigest() == unit["source_sha256"]
            and all(proof[k] == v for k, v in extent.items())
        )
        spans = markdown_intervals(body, proof["boundaries"], x, y)
        info.update(
            section=title,
            section_basis="standalone",
            paragraph_basis="recovered_markdown",
            archive_route="may_markdown",
            archive_sha256=proof["raw_sha256"],
            index_url=row["url"],
            omitted_note_markers=0,
        )
    else:
        require(
            source_meta["status"] == "included"
            and not source_meta.get("derived")
            and clean(section)
            and count == 1
        )
        path = pc.DATA / f"markdown/philosophy/{w}.{lang}.md"
        body = pc._document(path, unit["source_sha256"], pc._stamped(path))
        require(compact(section) in compact(body[lo : lo + 550]))
        plan = plans[source_meta["manifest_output_id"]]
        require(
            plan["language"] == lang and plan["id"] == source_meta["manifest_output_id"]
        )
        soup, url, digest, route = publication(home, plan, stage, manifest, literal)
        spans, removed = html_intervals(soup, body, (lo, hi), x, y)
        info.update(
            section=section,
            section_basis="standalone"
            if section == title and source_meta["section_count"] == 1
            else "chapter",
            paragraph_basis="publisher_html",
            archive_route=route,
            archive_sha256=digest,
            index_url=plan["source_url"],
            url=url,
            omitted_note_markers=removed,
        )
    require(body[x:y] == literal)
    require(publisher_url(info["url"], lang) and publisher_url(info["index_url"], lang))
    for name, span in zip(("before", "focus", "after"), spans, strict=True):
        if span:
            hits = db.execute(
                "select eligible from passages where work_id=? and lang=? and start_offset<? and end_offset>?",
                (w, lang, span[1], span[0]),
            ).fetchall()
            require(hits and all(r[0] for r in hits))
        info[name] = _span(body, span, "verse" if unit["kind"] == "verse" else None)
    info.update(clip_start=x - spans[1][0], clip_end=y - spans[1][0])
    require(info["focus"]["text"][info["clip_start"] : info["clip_end"]] == literal)
    return info, entry["slots"]


def load_context(*, home=None):
    home = pc._root(home)
    folder = home / "calibration"
    packet = sample.read_packet(folder)
    meta = json.loads(sample._pinned(folder, "private.json", sample.PRIVATE))
    require(
        meta["snapshot_sha256"] == sa.SNAPSHOT
        and meta["quarantine_sha256"] == sa.QUARANTINE
        and meta["blind_sha256"] == sample.BLIND
    )
    registry = {
        r["work_id"]: r
        for r in json.loads(
            origin.pinned(pc.DATA / "philosophy/works.json", pc.REGISTRY_SHA256)
        )["works"]
    }
    plans = {
        r["id"]: r
        for r in json.loads(
            origin.pinned(origin.ARCHIVE / "final_plan.json", origin.PLAN)
        )["outputs"]
    }
    stage = {
        r["id"]: r
        for r in json.loads(
            origin.pinned(origin.ARCHIVE / "staged_sources.json", origin.STAGED)
        )["items"]
    }
    manifest = {
        r["url"]: r
        for r in map(
            json.loads,
            origin.pinned(
                home / "acquisition/manifest.jsonl", recovery.BASE
            ).splitlines(),
        )
    }
    db, recovered, blocked = sa._open(home, True)
    result = {}
    with closing(db):
        for item in packet:
            key = item["id"]
            row = meta["items"][key]
            if row["control"] or (row["a"]["lang"], row["b"]["lang"]) != ("en", "vi"):
                continue
            record = {}
            for side, other in [("a", "b"), ("b", "a")]:
                context, slots = _side(
                    home,
                    db,
                    recovered,
                    blocked,
                    row[side],
                    item[side],
                    registry,
                    plans,
                    stage,
                    manifest,
                )
                slot = slots[row[other]["lang"]]
                require(
                    any(
                        e["target_id"] == row[other]["unit_id"]
                        and e["block_id"] == row["block_id"]
                        for e in slot["evidence"]
                    )
                )
                record[side] = context
            result[key] = record
    require(len(result) == 12 and ann._digest(result) == CONTEXT_SHA256)
    return result


def summary(data):
    entries = [u for pair in data.values() for u in pair.values()]
    return dict(
        cards=len(data),
        sides=len(entries),
        digest=ann._digest(data),
        routes=dict(Counter(r["archive_route"] for r in entries)),
        sections=dict(Counter(r["section_basis"] for r in entries)),
        paragraphs=sum(
            int(bool(r[k])) for r in entries for k in ("before", "focus", "after")
        ),
        markers=sum(r["omitted_note_markers"] for r in entries),
    )


if __name__ == "__main__":
    import sys

    sys.addaudithook(pc._offline)
    print(json.dumps(summary(load_context())))
