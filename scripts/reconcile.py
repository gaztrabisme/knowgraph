"""Read-only local reconciliation of source gaps. Outputs contain locators only."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
import re
import unicodedata
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

BASE_HASH = "232c4d727da7d53eb531826486959f057cef1dee69cfade936ad85595efd1afc"
DOCS = Path.home() / "Documents"
DEFAULT_HOME = Path(
    os.environ.get("KNOWGRAPH_HOME", DOCS / "Study/knowgraph-data")
).expanduser()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path, limit=64 * 1024**2):
    if (
        not path.is_file()
        or path.resolve() != path.absolute()
        or path.stat().st_size > limit
    ):
        raise ValueError("Unsafe reconciliation input")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Oversized reconciliation input")
    return data


def blob(root, row):
    digest = row["sha256"]
    if (
        row["status"] != "ok"
        or not re.fullmatch("[0-9a-f]{64}", digest)
        or row["path"] != f"blobs/{digest}.{row['format']}"
        or row["format"] not in {"pdf", "html"}
    ):
        raise ValueError("Invalid archive locator")
    data = read(root / row["path"])
    if len(data) != row["bytes"] or sha(data) != digest:
        raise ValueError("Archive hash mismatch")
    return data


def ref(row):
    return {k: row[k] for k in ("url", "work_id", "path", "sha256", "edition")}


def norm(line):
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFC", line).casefold()).strip()


def page_hits(pages, title, date):
    # Preserve diacritics and require a standalone heading plus a nearby full date.
    key = norm(title)
    stamp = re.compile(
        rf"\b0?{date.day}\s+tháng\s+0?{date.month}\s+(?:năm\s+)?{date.year}\b", re.I
    )
    for i, lines in enumerate(pages):
        for j, line in enumerate(lines):
            if not key or norm(line) != key:
                continue
            window = [(i + 1, s) for s in lines[j + 1 :]]
            if i + 1 < len(pages):
                window.extend((i + 2, s) for s in pages[i + 1])
            for datepage, s in window[:24]:
                if stamp.search(s):
                    yield {"page": i + 1, "heading_line": j + 1, "date_page": datepage}
                    break


def pdf_pages(data):
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if not 0 < doc.page_count <= 1000:
            raise ValueError("Unexpected PDF size")
        return [page.get_text("text").splitlines() for page in doc]


def english(root, rows, row):
    parent = rows[row["parent_url"]]
    if parent["lang"] != "en":
        raise ValueError("Cross-language parent")
    soup = BeautifulSoup(blob(root, parent), "html.parser")
    links = [
        t["href"]
        for t in soup.select("a[href]")
        if urljoin(parent["url"], t["href"]) == row["url"]
    ]
    if not links:
        raise ValueError("No literal archived source link")
    entry = dict(
        lang="en",
        failed_url=row["url"],
        parent=ref(parent),
        status="unresolved",
        evidence=[],
    )
    for name in links:
        if re.fullmatch("[A-Za-z0-9_-]+", name) and (
            soup.find(id=name) or soup.find(attrs={"name": name})
        ):
            entry.update(
                status="same_page_anchor", evidence=[{"name": name, **ref(parent)}]
            )
            break
    if (
        row["format"] == "doc"
        and parent["work_id"] == row["work_id"]
        and parent.get("text_chars", 0) > 1000
    ):
        entry.update(status="alternate_html", evidence=[ref(parent)])
    if entry["status"] == "unresolved":
        indexes = [
            v
            for v in rows.values()
            if v["kind"] == "index"
            and v["lang"] == "en"
            and v["status"] == "ok"
            and urlsplit(v["url"]).hostname == urlsplit(row["url"]).hostname
            and Path(urlsplit(v["url"]).path).name
            == Path(urlsplit(row["url"]).path).name
        ]
        if len(indexes) == 1:
            blob(root, indexes[0])
            entry.update(status="navigation_index", evidence=[ref(indexes[0])])
    return entry


def reconcile(root, manifest, inventory, worksheet):
    rows = {x["url"]: x for x in manifest}
    if len(rows) != len(manifest):
        raise ValueError("Duplicate URLs")
    works = {
        x["work_id"]: x
        for x in manifest
        if x["lang"] == "vi" and x["kind"] == "writing" and x["format"] == "html"
    }
    books = [
        (r, pdf_pages(blob(root, r)))
        for r in manifest
        if r["lang"] == "vi"
        and r["kind"] == "book"
        and r["status"] == "ok"
        and r["format"] == "pdf"
        and norm(r["title"]) == "hồng ngâm iv"
    ]
    pending = []
    for rec in worksheet:
        if rec["status"] != "missing":
            continue
        row = works[rec["manifest_output_id"]]
        if row.get("derived_markdown") or row["text_status"] != "short_or_shell":
            raise ValueError("Shell set changed")
        blob(root, row)
        captured = [
            v
            for v in inventory["writings"]
            if v["language"] == "vi"
            and any(w["url"] == row["url"] for w in v["resources"])
        ]
        if len(captured) != 1:
            raise ValueError("Unresolved historical identity")
        version = captured[0]
        date = datetime.strptime(version["dates"][0], "%d/%m/%Y").date()
        variants = [
            rows[r["url"]]
            for r in version["resources"]
            if r["format"] == "pdf" and r["url"] in rows
        ]
        evidence = []
        for candidate in manifest:
            if (
                candidate["lang"] == "vi"
                and candidate["format"] == "pdf"
                and candidate["status"] == "ok"
                and candidate["parent_url"] == row["url"]
                and candidate["work_id"] == row["work_id"]
            ):
                pdf_pages(blob(root, candidate))
                evidence.append(dict(kind="linked_pdf", **ref(candidate)))
        for source, pages in books:
            for hit in page_hits(pages, row["title"], date):
                evidence.append(dict(kind="title_and_date", **hit, **ref(source)))
        pending.append(
            dict(
                lang="vi",
                registry_id=rec["work_id"],
                shell=ref(row),
                date=date.isoformat(),
                variants=[{"url": v["url"], "status": v["status"]} for v in variants],
                status="review" if evidence else "unresolved",
                evidence=evidence,
            )
        )
    pending.extend(
        english(root, rows, x)
        for x in manifest
        if x["lang"] == "en" and x["status"] == "error" and x["reason"] == "HTTP 404"
    )
    for x in pending:
        x.update(verified=False, review_required=True)
    return pending


def run(archive, inventory, worksheet, output):
    raw = read(archive / "manifest.jsonl")
    if sha(raw) != BASE_HASH:
        raise ValueError("Review a new inventory before changing the pinned snapshot")
    source = read(inventory)
    csv_data = read(worksheet)
    queue = reconcile(
        archive,
        list(map(json.loads, raw.splitlines())),
        json.loads(source),
        csv.DictReader(csv_data.decode().splitlines()),
    )
    if (
        Counter(x["lang"] for x in queue) != {"vi": 16, "en": 4}
        or len({x.get("registry_id") or x["failed_url"] for x in queue}) != 20
    ):
        raise ValueError("Unexpected reconciliation scope")
    summary = dict(
        source_sha256=sha(raw),
        inventory_sha256=sha(source),
        worksheet_sha256=sha(csv_data),
        by_language={
            lang: dict(Counter(x["status"] for x in queue if x["lang"] == lang))
            for lang in ("en", "vi")
        },
        evidence=dict(
            Counter(
                e["kind"] for x in queue if x["lang"] == "vi" for e in x["evidence"]
            )
        ),
        blocked_variants=sum(
            v["status"] == "blocked" for x in queue for v in x.get("variants", [])
        ),
    )
    if output.resolve() != output.absolute() or output.resolve().is_relative_to(
        archive.resolve()
    ):
        raise ValueError("Use a fresh, separate output directory")
    output.mkdir(mode=0o700)
    for name, records in [("queue.jsonl", queue), ("summary.json", [summary])]:
        with os.fdopen(
            os.open(
                output / name,
                os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
            ),
            "w",
        ) as f:
            for row in records:
                f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, default=DEFAULT_HOME / "acquisition")
    p.add_argument(
        "--inventory",
        type=Path,
        default=DOCS / "Codex/2026-09-28/i-x20/work/inventory.json",
    )
    p.add_argument(
        "--worksheet",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "wiki/recovery.csv",
    )
    p.add_argument("--output", type=Path, default=DEFAULT_HOME / "reconciliation")
    args = p.parse_args()
    print(json.dumps(run(**vars(args)), sort_keys=True))


if __name__ == "__main__":
    main()
