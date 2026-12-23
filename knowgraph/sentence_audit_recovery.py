"""Replay the short list of Vietnamese recoveries without using the extractor."""

from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from unicodedata import normalize

from bs4 import BeautifulSoup

from . import alignment_check as check
from . import annotations as ann
from .ingest import REGISTRY_SHA256
from .parallel_audit import require
from .partner import simplified

MANIFEST = "dfa7af4e1a16d6fa2caa82d6bfdf740912e6538d2652bec5a22d18aa05423eb4"
INVENTORY = "13579ace094abf3b272b78d637bee4b33ed89f0a4d603b728e0174f25d703b13"
ACQUISITION = "232c4d727da7d53eb531826486959f057cef1dee69cfade936ad85595efd1afc"
STAGED = "68fbb3302bd0fdde3df19e790a75b93fe9e52da079dea5bfefac293f7bebfeed"
ARCHIVE = Path.home() / "Documents/Codex/2026-09-28/i-x20/work"
MAY = Path.home() / "Documents/Study/Falun"


def publisher(url):
    u = urlsplit(url)
    require(
        u.scheme == "https"
        and u.netloc == "vn.minghui.org"
        and not u.query
        and not u.fragment
        and not re.search(r"[\s\\\x00-\x1f]", url),
        "Untrusted publication URL",
    )


def key(s):
    return "".join(x for x in normalize("NFC", s.casefold()) if x.isalnum())


def check_text(text):
    require(
        simplified(text) and len(text) >= 80 and re.search("[ăâđêơôưạ-ỹ]", text, re.I),
        "Not Vietnamese evidence",
    )
    require(
        not re.search(
            r"[\x00-\x09\x0b-\x1f\ufffd<>]|https?://|(?:data|javascript):", text, re.I
        ),
        "Invalid recovery content",
    )


def published(row, source):
    url = row["url"]
    publisher(url)
    ev = row["evidence"]
    when = datetime.strptime(ev["dates"][0].replace("/", "-"), "%d-%m-%Y").date()
    kind = row["provenance"]
    title = key(ev["title"])
    if kind == "may_markdown":
        parts = source.decode().split("---", 2)
        require(
            len(parts) == 3 and not parts[0].strip() and url == ev["shell_url"],
            "Unrecorded URL",
        )
        front = set(parts[1].splitlines())
        require(
            {
                f'source_url: "{url}"',
                "language: vi",
                "category: jingwen",
                "crawled_at: 2026-05-04",
            }
            <= front,
            "Unbound May metadata",
        )
        lines = [s.strip() for s in parts[2].splitlines() if s.strip()]
        lo, hi = ev["first_nonblank"] - 1, ev["last_nonblank"]
        require(
            0 < lo < hi < len(lines) and key(lines[0]) == title == key(lines[lo]),
            "Wrong document identity",
        )
        require(
            any(re.fullmatch("[●• ]{15,}", x) for x in lines[hi:]), "Missing boundary"
        )
        lines = lines[lo:hi]
        signature = lines[1:3] if ev["boundaries"] == "lecture" else lines[-2:]
        require(
            any(
                "hồng chí" in s.casefold() or s.casefold() == "sư phụ"
                for s in signature
            ),
            "Unsigned selection",
        )
    else:
        import pymupdf

        start, end = ev["pages"]
        with pymupdf.open(stream=source, filetype="pdf") as pdf:
            require(
                1 <= start <= end <= len(pdf) <= 500 and end - start <= 1,
                "Unsafe source extent",
            )
            raw = [
                s.strip()
                for n in range(start - 1, end)
                for s in pdf[n].get_text().splitlines()
                if s.strip()
            ]
            if kind == "linked_pdf":
                require(
                    start == 1
                    and end == len(pdf) == 2
                    and key(raw[0]) == title
                    and "hồng chí" in raw[-2].lower(),
                    "PDF identity",
                )
                lines = raw
            else:
                require(
                    kind == "anthology_alternative"
                    and ev["date"] == when.isoformat()
                    and row["edition"] == "Hồng Ngâm IV · bản nghĩa",
                    "Undeclared alternative",
                )
                lines = [line for line in raw if not line.isdigit()]
                lo, hi = ev["first_nonblank"] - 1, ev["last_nonblank"]
                require(
                    0 < lo < hi <= len(lines)
                    and title in map(key, lines[:lo])
                    and lines[lo - 1].lower().endswith("nghĩa:"),
                    "Anthology boundary",
                )
                lines = lines[lo:hi]
                require(
                    list(map(int, re.findall(r"\d+", lines[-1])))
                    == [when.day, when.month, when.year],
                    "Anthology date",
                )
    text = "\n".join(lines)
    require(
        str(when.year) in text
        and sha256(text.encode()).hexdigest() == row["source_sha256"],
        "Wrong transcription",
    )
    check_text(text)
    return text


def recoveries(home):
    directory = home / "sentences/recovery"
    rows = check._json(directory / "editions.json", MANIFEST)
    registry = check._json(ann.SOURCE / "philosophy/works.json", REGISTRY_SHA256)[
        "works"
    ]
    skipped = {
        r["work_id"]: r
        for r in registry
        if r["languages"].get("vi", {}).get("status") == "skipped"
    }
    require(
        len(rows) == len(skipped) == 50
        and {x["work_id"] for x in rows} == skipped.keys(),
        "Missing shell decisions",
    )
    record = {
        x["id"]: x
        for x in check._json(ARCHIVE / "staged_sources.json", STAGED)["items"]
    }
    store = home / "acquisition"
    acquired = {
        r["url"]: r
        for r in map(
            json.loads, check._read(store / "manifest.jsonl", ACQUISITION).splitlines()
        )
    }
    approved = {}
    sources = set()
    count = Counter()
    for row in rows:
        r = row["evidence"]
        publisher(r["shell_url"])
        publisher(r["shell_final_url"])
        wid = row["work_id"]
        reg = skipped[wid]
        item = record[r["source_item_id"]]
        shell = acquired[r["shell_url"]]
        require(
            reg["languages"]["vi"]["manifest_output_id"] == r["manifest_output_id"]
            and item["dates"] == r["dates"]
            and shell["work_id"] == item["id"]
            and shell["status"] == "ok",
            "Registry provenance",
        )
        require(
            shell["lang"] == row["lang"] == item["language"] == "vi"
            and shell["sha256"] == r["shell_sha256"]
            and shell["path"] == "blobs/" + shell["sha256"] + ".html"
            and urlsplit(shell["parent_url"]).netloc == "vi.falundafa.org",
            "Shell parent",
        )
        require(
            any(
                s["url"] == r["shell_url"]
                and s["final_url"] == r["shell_final_url"]
                and s["sha256"] == r["shell_sha256"]
                for s in item["sources"]
            ),
            "Publication trail",
        )
        title = key(r["title"])
        html = BeautifulSoup(
            check._read(store / shell["path"], shell["sha256"]), "html.parser"
        )
        require(
            key(reg["titles"]["vi"]) == title == key(shell["title"])
            and title in key(html.get_text(" ")),
            "Title mismatch",
        )
        if row["status"] == "held":
            require(
                not {"url", "source_sha256", "source_path", "edition"} & row.keys(),
                "Published held source",
            )
            count["held"] += 1
            continue
        kind = row["provenance"]
        require(
            row["status"] == "available"
            and row["certified"] is False
            and row["chapter_id"] == "recovered-" + wid
            and simplified(row["edition"])
            and row["source_path"] == row["source_sha256"] + ".txt",
            "Unsafe recovery",
        )
        if kind == "may_markdown":
            require(
                re.fullmatch(r"teachings/vi/jingwen/[^/]+\.md", r["raw_path"]),
                "May path",
            )
            archive = MAY
        else:
            archive = store
            record_pdf = acquired[row["url"]]
            require(
                record_pdf["status"] == "ok"
                and record_pdf["lang"] == "vi"
                and record_pdf["path"]
                == r["raw_path"]
                == "blobs/" + r["raw_sha256"] + ".pdf"
                and record_pdf["sha256"] == r["raw_sha256"]
                and record_pdf["parent_url"] == r["parent_url"],
                "PDF provenance",
            )
            require(
                (kind == "linked_pdf" and r["parent_url"] == r["shell_url"])
                or (
                    kind == "anthology_alternative"
                    and key(record_pdf["title"]) == "hồngngâmiv"
                    and urlsplit(r["parent_url"]).netloc == "vi.falundafa.org"
                ),
                "Wrong publication",
            )
        text = published(row, check._read(archive / r["raw_path"], r["raw_sha256"]))
        dest = directory / row["source_path"]
        require(
            not dest.stat().st_mode & 0o077
            and check._read(dest, row["source_sha256"]).decode() == text
            and row["source_sha256"] not in sources,
            "Stale recovery",
        )
        sources.add(row["source_sha256"])
        approved[wid] = dict(row, text=text)
        count[kind] += 1
    require(
        {p.name for p in directory.iterdir()}
        == {"editions.json", "inventory.json"} | {d + ".txt" for d in sources},
        "Unexpected publication",
    )
    audit_inventory(home, registry, approved, acquired)
    return approved, dict(count)


def audit_inventory(home, registry, approved, acquired):
    inventory = check._json(home / "sentences/recovery/inventory.json", INVENTORY)
    rows = {item["work_id"]: item for item in inventory["works"]}
    require(
        len(rows) == len(registry) == len(inventory["works"])
        and inventory["registry_sha256"] == REGISTRY_SHA256,
        "Inventory drift",
    )
    for w in registry:
        wid = w["work_id"]
        item = rows[wid]
        expected = {
            k: s["status"]
            for k, s in w["languages"].items()
            if k in {"vi", "en", "zh-Hans"}
        }
        require(
            set(item["original"]) == {k for k, s in expected.items() if s == "included"}
            and item["vi_recovery"] == approved.get(wid, {}).get("provenance"),
            "Unexpected edition",
        )
        require(
            {p["lang"] for p in item["other_held"]}
            == {k for k, s in expected.items() if s != "included" and k != "vi"},
            "Missing withheld row",
        )
        for held in item["other_held"]:
            r = acquired[held["url"]]
            require(
                r["lang"] == held["lang"]
                and held["sha256"] == r["sha256"]
                and r["path"] == "blobs/" + r["sha256"] + "." + r["format"],
                "Held source mismatch",
            )
            check._read(home / "acquisition" / r["path"], r["sha256"])
    appendix = inventory["rescue"]
    packet = check._json(home / "pilot/alignment/archive-candidates.json", check.EXTRA)
    (entry,) = packet["p1_3"]["candidates"]
    require(
        appendix.items() <= entry.items()
        and appendix["via_proxy"]
        and urlsplit(appendix["url"]).netloc == "vi.falundafa.org",
        "Archive evidence",
    )
    sept = check._read(
        ARCHIVE.parent / entry["archive_relative_path"], entry["source_sha256"]
    ).decode()
    may = check._read(
        MAY / "teachings/vi/other/gp-my-quoc-1997.md", entry["may_sha256"]
    ).decode()
    require(
        entry["url"] in may[:512]
        and len(entry["text"]) == 781
        and entry["text"]
        == sept[entry["start_offset"] : entry["end_offset"]]
        == may[entry["may_start_offset"] : entry["may_end_offset"]],
        "Archive offset drift",
    )
    check_text(entry["text"])
