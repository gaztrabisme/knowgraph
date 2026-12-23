"""Independent acceptance checks frozen before inspection of the EN/VI page.

Exact prior order for the two priority cards; twelve source-only pairs, no previous
answers or aids. Replay title, chapter, surrounding paragraphs and clipped selection
against local source bytes. Keep the old review and its validator available. Test
wide and 360-pixel Chromium side by side, no horizontal overflow, no external
traffic, version-bound synthetic exports and resume. Never log source fragments.

Set KNOWGRAPH_CALIBRATION_AUDIT=1 only to include the host's private fixtures.
"""

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import os
import re
from urllib.parse import urlsplit

import pytest

from knowgraph import annotations as ann, calibration_audit as scores
from knowgraph import calibration_audit_packet as packet, sentence_audit_recovery as rec
from knowgraph.partner import home_dir
from knowgraph.parallel_audit import require
from knowgraph.sentence_audit_reader import _page

LEGACY = "36f629e148304d72bfc0fd396129944c38c4c2bbc2e82260ae7b1d11ae483938"
CONTEXT_KEYS = set(
    "unit_id lang work_id title chapter_id section edition source_sha256 start_offset end_offset url recovered provenance kind before focus after clip_start clip_end section_basis turn paragraph_basis archive_sha256 archive_route index_url omitted_note_markers".split()
)
PARAGRAPH_KEYS = {"text", "start_offset", "end_offset", "kind"}
HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
PRIVATE = pytest.mark.skipif(
    os.environ.get("KNOWGRAPH_CALIBRATION_AUDIT") != "1",
    reason="requires private published review",
)


def shape(raw):
    require(not HAN.search(raw.decode()), "Contains Chinese characters")
    data = _page(raw)
    require(
        set(data) == {"schema", "version", "items", "priority"}
        and len(data["items"]) == 12
        and len(data["priority"]) == 2,
        "Unexpected page envelope",
    )
    tokens = set()
    for row in data["items"]:
        require(
            set(row) == {"id", "sides"}
            and row["id"] not in tokens
            and re.fullmatch("[a-f0-9]{16}", row["id"]),
            "Unexpected review item",
        )
        tokens.add(row["id"])
        require(
            [s["lang"] for s in row["sides"]] == ["en", "vi"], "Wrong language order"
        )
        for side in row["sides"]:
            require(set(side) == CONTEXT_KEYS, "Unexpected side fields")
            require(
                side["focus"]
                and all(
                    v is None or set(v) == PARAGRAPH_KEYS
                    for v in [side[k] for k in ("before", "focus", "after")]
                ),
                "Unexpected paragraph fields",
            )
    require(
        set(data["priority"]) < tokens and len(set(data["priority"])) == 2,
        "Wrong priority",
    )
    return data


def exact_context(side, original, text, lo, hi):
    """Independently derive every locator, including the relative display clip."""
    require(
        sha256(text.encode()).hexdigest()
        == original["source_sha256"]
        == side["source_sha256"],
        "Changed edition bytes",
    )
    for k in (
        "unit_id",
        "lang",
        "work_id",
        "chapter_id",
        "edition",
        "start_offset",
        "end_offset",
        "kind",
        "recovered",
        "provenance",
    ):
        require(original[k] == side[k], "Changed original locator")
    focus = side["focus"]
    x, y = side["clip_start"], side["clip_end"]
    require(
        type(x) is int
        and type(y) is int
        and 0 <= x < y <= len(focus["text"])
        and (focus["start_offset"] + x, focus["start_offset"] + y)
        == (original["start_offset"], original["end_offset"]),
        "Wrong clip bounds",
    )
    require(focus["text"][x:y] == original["text"], "Wrong highlighted selection")
    cursor = lo
    for key in ("before", "focus", "after"):
        part = side[key]
        if part is None:
            continue
        a, b = part["start_offset"], part["end_offset"]
        require(
            type(a) is int and type(b) is int and cursor <= a < b <= hi,
            "Paragraph outside chapter",
        )
        require(
            text[a:b] == part["text"] and part["text"].strip(),
            "Invented or empty paragraph",
        )
        require(not HAN.search(text[a:b]), "Unexpected script")
        cursor = b
    return bool(side["before"]), bool(side["after"])


def _load(home):
    root = home / "calibration"
    old = packet.read(root / "review-vi-v1.html")
    require(sha256(old).hexdigest() == LEGACY, "Changed legacy review")
    legacy = _page(old)
    raw = packet.read(root / "review-vi.html")
    require(
        raw == packet.read(root / "review-en-vi.html"), "Different publication aliases"
    )
    current = shape(raw)
    require(
        current["version"] != legacy["version"]
        and current["schema"] != legacy["schema"],
        "Stale import boundary",
    )
    expected = {
        d["id"]: {s["original"]["lang"]: s["original"] for s in d["sides"]}
        for d in legacy["items"]
        if d["reader"]
    }
    priority = [k for k in legacy["priority"] if k in expected]
    require(
        len(expected) == 12 and expected.keys() == {d["id"] for d in current["items"]},
        "Lost known pair or added unrelated pair",
    )
    require(
        priority
        == current["priority"]
        == [d["id"] for d in current["items"] if d["id"] in priority],
        "First suggested pair changed",
    )
    return current, expected


def test_detects_edited_shifted_and_cross_chapter_text():
    text = "Start. First. Last."

    def para(a, b):
        return dict(text=text[a:b], start_offset=a, end_offset=b, kind="prose")

    original = dict(
        unit_id="s",
        lang="en",
        work_id="work",
        chapter_id="one",
        edition="v1",
        start_offset=7,
        end_offset=13,
        kind="prose",
        recovered=False,
        provenance=None,
        text="First.",
        source_sha256=sha256(text.encode()).hexdigest(),
    )
    s = dict(
        original,
        focus=para(7, 13),
        before=para(0, 6),
        after=para(14, 19),
        clip_start=0,
        clip_end=6,
    )
    assert exact_context(s, original, text, 0, len(text)) == (True, True)
    for bad in (
        dict(s, clip_start=1),
        dict(s, before=dict(s["before"], text="Wrong")),
        dict(s, focus=para(14, 19)),
        dict(s, after=para(7, 13)),
        dict(s, edition="stale"),
    ):
        with pytest.raises(ValueError):
            exact_context(bad, original, text, 0, len(text))
    with pytest.raises(ValueError):
        exact_context(s, original, text, 0, 14)
    with pytest.raises(ValueError):
        exact_context(s, original, text + " ", 0, len(text))


@PRIVATE
def test_published_originals_and_metadata():
    audit(home_dir())


def _compact(text):
    return "".join(text.split())


def _publication(home, manifest, started, side, source):
    """Find a unique native paragraph in the canonical page or its recorded children."""
    from bs4 import BeautifulSoup

    def candidates(item):
        if (
            item.get("lang") != side["lang"]
            or item.get("status") != "ok"
            or item.get("format") != "html"
        ):
            return []
        require(
            item["path"] == "blobs/" + item["sha256"] + ".html",
            "Unreviewed archive path",
        )
        html = BeautifulSoup(
            rec.check._read(home / "acquisition" / item["path"], item["sha256"]),
            "html.parser",
        )
        paragraphs = [
            q for q in html.select("p") if any(ch.isalpha() for ch in q.get_text())
        ]
        focus = _compact(source["text"])
        return [
            (i, paragraphs, item["url"])
            for i, s in enumerate(paragraphs)
            if focus in _compact(s.get_text())
        ]

    hits = candidates(manifest[started])
    if not hits:
        hits = [
            hit
            for entry in manifest.values()
            if entry.get("parent_url") == started
            for hit in candidates(entry)
        ]
    require(len(hits) == 1, "Unverifiable publication boundary")
    i, paragraphs, url = hits[0]
    omitted = 0
    for key, j in (("before", i - 1), ("focus", i), ("after", i + 1)):
        if 0 <= j < len(paragraphs):
            require(side[key] is not None, "Lost paragraph")
            archived = paragraphs[j]
            text = _compact(side[key]["text"])
            if text != _compact(archived.get_text()) and key != "focus":
                for marker in archived.select("sup > a"):
                    if marker.get_text().strip().isdecimal():
                        marker.decompose()
                        omitted += 1
            require(
                text == _compact(archived.get_text()),
                "Incomplete or unrelated publication paragraph",
            )
        else:
            require(side[key] is None, "Crossed a publication boundary")
    require(side["omitted_note_markers"] == omitted <= 1, "Missing footnote disclosure")
    return url


def audit(home):
    from knowgraph import (
        calibration_review as legacy,
        calibration_review_en_vi as current,
    )

    data, expected = _load(home)
    require(
        sha256(data["priority"][0].encode()).hexdigest()
        == "097b268f2427b21038fca4750072d9e4bb4df465be39322107172e486718c75e",
        "Changed first suggested source",
    )
    registry = rec.check._json(
        ann.SOURCE / "philosophy/works.json", rec.REGISTRY_SHA256
    )
    books = {w["work_id"]: w for w in registry["works"]}
    plans = {
        i["id"]: i
        for i in rec.check._json(rec.ARCHIVE / "final_plan.json", rec.check.PLAN)[
            "outputs"
        ]
    }
    acquired = {
        s["url"]: s
        for s in map(
            json.loads,
            rec.check._read(
                home / "acquisition/manifest.jsonl", rec.ACQUISITION
            ).splitlines(),
        )
    }
    recovered, _ = rec.recoveries(home)
    stats = Counter()
    identity = ann._digest(
        [scores.BLIND, packet.SNAPSHOT, packet.QUARANTINE, packet.RUBRIC]
    )
    require(
        data["version"]
        == ann._digest([identity, {k: v for k, v in data.items() if k != "version"}]),
        "Changed review version",
    )
    with closing(packet.checked_db(home)) as db:
        for row in data["items"]:
            for s in row["sides"]:
                wid, lang, chapter = s["work_id"], s["lang"], s["chapter_id"]
                original = expected[row["id"]][lang]
                work = books[wid]
                title = work["titles"][lang]
                require(
                    s["title"] == title
                    and len(title) > 4
                    and s["section"] not in {wid, chapter},
                    "Invalid work title",
                )
                if s["recovered"]:
                    restored = recovered[wid]
                    text = restored["text"]
                    section = title
                    url = restored["url"]
                    main = url
                    archive = restored["evidence"]["raw_sha256"]
                    route = "may_markdown"
                    cursor = s["before"]["start_offset"]
                    for key in ("before", "focus", "after"):
                        part = s[key]
                        a, b = part["start_offset"], part["end_offset"]
                        require(
                            (not a or text[a - 1] == "\n")
                            and (b == len(text) or text[b] == "\n")
                            and not text[cursor:a].strip(),
                            "Partial or skipped Markdown line",
                        )
                        cursor = b
                    stats["recovered"] += 1
                else:
                    path = f"{wid}.{lang}"
                    text = rec.check._read(
                        ann.SOURCE / "markdown/philosophy" / f"{path}.md",
                        original["source_sha256"],
                    ).decode()
                    chunks = rec.check._json(
                        ann.SOURCE / "chunks/philosophy" / f"{path}.json"
                    )
                    (section,) = {
                        p["metadata"]["section_title"]
                        for p in chunks["children"]
                        if p["metadata"]["section_key"] == chapter
                    }
                    main = plans[work["languages"][lang]["manifest_output_id"]][
                        "source_url"
                    ]
                    url = _publication(home, acquired, main, s, original)
                    archive = acquired[url]["sha256"]
                    route = "direct" if main == url else "chapter_link"
                    stats["direct" if main == url else "child"] += 1
                require(
                    s["url"] == url
                    and s["index_url"] == main
                    and s["archive_sha256"] == archive
                    and s["archive_route"] == route
                    and s["turn"] == s["kind"]
                    and s["paragraph_basis"]
                    == ("recovered_markdown" if s["recovered"] else "publisher_html"),
                    "Wrong paragraph provenance",
                )
                stats["omitted_notes"] += s["omitted_note_markers"]
                require(
                    s["section"] == section
                    and s["section_basis"]
                    == ("standalone" if title == section else "chapter"),
                    "Unattested chapter",
                )
                stats[s["section_basis"]] += 1
                require(
                    urlsplit(url).scheme == "https"
                    and urlsplit(url).netloc
                    in {
                        "vi.falundafa.org",
                        "en.falundafa.org",
                        "vn.minghui.org",
                        "en.minghui.org",
                    },
                    "Not an archival publication",
                )
                lo, hi = db.execute(
                    "select min(start_offset),max(end_offset) from passages where work_id=? and lang=? and chapter_id=? and source_sha256=?",
                    (wid, lang, chapter, s["source_sha256"]),
                ).fetchone()
                prev, nxt = exact_context(s, original, text, lo, hi)
                stats["previous"] += prev
                stats["following"] += nxt
                if row["id"] == data["priority"][0]:
                    require(prev and nxt, "First pair missing neighbors")
    old = _page(packet.read(home / "calibration/review-vi-v1.html"))
    fixture = dict(
        schema=old["schema"],
        version=old["version"],
        answers=[
            dict(id=data["priority"][0], role="reader", value="later", originals=False)
        ],
    )
    require(legacy.validate(fixture, old)["skipped"] == 1, "Legacy fixture failed")
    with pytest.raises(ValueError):
        current.validate(fixture, data)
    return dict(stats)


def fixture_deck():
    def side(lang):
        text = "Text </script><script>bad</script> here."

        def paragraph(value):
            return dict(text=value, start_offset=0, end_offset=len(value), kind="prose")

        return dict(
            unit_id="demo",
            lang=lang,
            work_id="sample",
            title="Safe <b>title</b>",
            chapter_id="section",
            section="Test section",
            edition="1",
            source_sha256="a" * 64,
            start_offset=0,
            end_offset=len(text),
            url=None,
            recovered=False,
            provenance=None,
            kind="prose",
            before=None,
            focus=paragraph(text),
            after=None,
            clip_start=0,
            clip_end=len(text),
            section_basis="chapter",
            turn="prose",
            paragraph_basis="publisher_html",
            archive_sha256="b" * 64,
            archive_route="direct",
            index_url=None,
            omitted_note_markers=0,
        )

    items = [dict(id=f"{i:016x}", sides=[side("en"), side("vi")]) for i in range(12)]
    return dict(
        schema="knowgraph.en-vi-context.v2",
        version="0" * 64,
        items=items,
        priority=[items[0]["id"], items[1]["id"]],
    )


def test_escaping_and_resume_contract():
    from knowgraph import calibration_review_en_vi as ui

    d = fixture_deck()
    raw = ui.render(d).encode()
    assert shape(raw) == d and b"<script>bad</script>" not in raw
    valid = dict(
        schema=d["schema"],
        version=d["version"],
        answers=[
            dict(id=d["priority"][0], value="P"),
            dict(id=d["priority"][1], value="later"),
        ],
    )
    assert ui.validate(valid, d) == dict(checked=2, reviewed=1, skipped=1)
    for fault in (
        dict(valid, version="stale"),
        dict(valid, comment="bad"),
        dict(valid, answers=valid["answers"] * 2),
        dict(valid, answers=[dict(id="unknown", value="U")]),
        dict(valid, answers=[dict(id=d["priority"][0], value="yes")]),
    ):
        with pytest.raises(ValueError):
            ui.validate(fault, d)


def test_page_with_hidden_aids_or_wrong_language_is_invalid():
    from knowgraph import calibration_review_en_vi as ui

    for change in (
        {"lang": "zh-Hans"},
        {"aid": "translated text"},
        {"vote": "P"},
        {"work_id": "\u4e2d"},
    ):
        deck = fixture_deck()
        deck["items"][0]["sides"][0].update(change)
        with pytest.raises(ValueError):
            shape(ui.render(deck).encode())
