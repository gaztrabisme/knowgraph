"""Build a private, offline library and a linked copy of the calibration page."""

import argparse
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import quote

from . import annotations, pilot_review
from .partner import home_dir, simplified

PILOT_SHA = "ec63600db91cda66f26bd8f51f2cb7b7a168b0727dc640e4b89894d3694695f3"
LANGS = ("vi", "en", "zh-Hans")
REASONS = {
    "proposed": {"direct_anchor"},
    "partial": {"boundary_group", "anchored_window"},
    "uncertain": {
        "weak_evidence",
        "repeated_text",
        "sequence_conflict",
        "layout_duplicate",
    },
    "withheld": {"source_script", "target_script", "semantic_conflict"},
    "missing": {"language_absent"},
}
LOCATOR = (
    "passage_id",
    "work_id",
    "lang",
    "chapter_id",
    "edition",
    "source_sha256",
    "start_offset",
    "end_offset",
    "text",
)


def require(ok):
    if not ok:
        raise ValueError("Invalid reader evidence or private destination")


def text(value):
    require(type(value) is str and value.strip() and simplified(value))
    return value


def private(root):
    require(root.resolve() == root)
    root.mkdir(mode=0o700, exist_ok=True)
    require(
        root.is_dir()
        and root.stat().st_uid == os.getuid()
        and root.stat().st_mode & 0o077 == 0
    )
    return root


def render(template, payload):
    template = template.replace(
        "%%common%%", Path(__file__).with_name("parallel.css").read_text()
    )
    for tag in ("style", "script"):
        block = template.split("<" + tag + ">")[1].split("</" + tag + ">")[0]
        encoded = b64encode(sha256(block.encode()).digest()).decode()
        template = template.replace("%%" + tag + "%%", encoded)
    escaped = (
        pilot_review._json(payload)
        .replace("&", r"\u0026")
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
    )
    return template.replace("%%data%%", escaped)


def _titles():
    from .ingest import REGISTRY_SHA256

    raw = annotations._read(annotations.SOURCE / "philosophy/works.json")
    require(sha256(raw).hexdigest() == REGISTRY_SHA256)
    return {row["work_id"]: row["titles"] for row in json.loads(raw)["works"]}


def _book(records, titles):
    """Reject any edge that could expose a hidden row or an indirect group member."""
    records = [r for r in records if r["source"]["eligible"] is True]
    if not records:
        return None
    records.sort(
        key=lambda r: (
            LANGS.index(r["source"]["lang"]),
            r["source"]["start_offset"],
            r["source"]["passage_id"],
        )
    )
    ids = {r["source"]["passage_id"]: i for i, r in enumerate(records)}
    require(len(ids) == len(records))
    wid = text(records[0]["source"]["work_id"])
    names = {k: titles[k] for k in LANGS if titles.get(k) and simplified(titles[k])}
    book = dict(
        id=wid, title=next(iter(names.values()), wid), titles=names, counts=Counter()
    )
    rows = []
    for r in records:
        s = r["source"]
        lang = s["lang"]
        require(s["work_id"] == wid and set(r["slots"]) == set(LANGS) - {lang})
        a, b = s["start_offset"], s["end_offset"]
        require(
            type(a) is int
            and type(b) is int
            and 0 <= a < b
            and b - a == len(text(s["text"]))
        )
        require(re.fullmatch(r"[0-9a-f]{64}", s["source_sha256"]))
        book["counts"][lang] += 1
        item = dict(
            id=text(s["passage_id"]),
            lang=lang,
            text=s["text"],
            chapter=text(s["chapter_id"]),
            title=s.get("title") if s.get("title") and simplified(s["title"]) else "",
            edition=text(s["edition"]),
            sha=s["source_sha256"],
            start=a,
            end=b,
            group=text(r["group_id"]) if r.get("group_id") else "",
            slots={},
        )
        for code, slot in r["slots"].items():
            status, reason = slot["status"], slot["reason"]
            require(reason in REASONS.get(status, set()) and slot["certified"] is False)
            candidates = slot["targets"]
            require(
                len(candidates) <= 3
                and bool(candidates) == (status in ("proposed", "partial"))
            )
            evidence = {e["target_id"]: e["relation"] for e in slot["evidence"]}
            require(len(evidence) == len(slot["evidence"]) == len(candidates))
            links = []
            for target in candidates:
                pid = target["passage_id"]
                require(
                    pid in ids
                    and target["lang"] == code
                    and evidence.get(pid) in ("1:1", "1:N", "N:1", "N:M")
                )
                expected = records[ids[pid]]["source"]
                require(all(target[k] == expected[k] for k in LOCATOR))
                links.append([ids[pid], evidence[pid]])
            require(len({i for i, _ in links}) == len(links))
            item["slots"][code] = dict(
                status=status, reason=reason, links=sorted(links)
            )
        rows.append(item)
    return dict(book=book, rows=rows)


def _publish(path, data):
    if path.exists():
        previous = pilot_review._private_file(path, 32 * 1024**2)
        if previous == data.encode():
            return
    pilot_review._write(path, data)


def _original_deck(home):
    raw = pilot_review._private_file(home / "pilot/review-vi-sources.html")
    require(sha256(raw).hexdigest() == PILOT_SHA)
    deck = json.loads(
        raw.decode().split('id="data">')[1].split("</script>")[0],
        object_pairs_hook=pilot_review._unique,
    )
    require(pilot_review.render(deck).encode() == raw)
    data = annotations.load_version(home / "annotations" / annotations.PILOT)
    spans = {s["passage_id"]: s for s in data["spans"]}
    expected = {
        pilot_review._digest("row", data["version"], c["id"], pid)[:24]: spans[pid]
        for c in data["cases"]
        for pid in c["candidate_ids"]
    }
    by_pid = {}
    for card in deck["cards"]:
        for row in card["passages"]:
            span = expected[row["id"]]
            require(
                all(
                    row[k] == span[k]
                    for k in ("work_id", "chapter_id", "edition", "lang")
                )
            )
            require(row.get("original_text", row["text"]) == span["text"])
            by_pid[span["passage_id"]] = (row["id"], span)
    require(len(by_pid) == 60)
    return deck, by_pid


def build(home, records, titles, deck, pilot_rows):
    directory = private(home / "alignment")
    books = private(directory / "books")
    private(home / "pilot")
    catalog = []
    paths = {}
    seen = set()
    manifests = {}
    stats = Counter()
    template = Path(__file__).with_name("parallel_book.html").read_text()
    with tempfile.TemporaryDirectory(dir=books) as tmp:
        stage = Path(tmp)
        for wid, items in groupby(records, key=lambda r: r["source"]["work_id"]):
            batch = list(items)
            require(all(type(r["source"]["eligible"]) is bool for r in batch))
            stats["total"] += len(batch)
            page = _book(batch, titles[wid])
            if not page:
                continue
            filename = sha256(wid.encode()).hexdigest()[:20] + ".html"
            require(filename not in manifests)
            pids = []
            for row in page["rows"]:
                pid = row["id"]
                require(pid not in seen)
                seen.add(pid)
                pids.append(pid)
                stats.update(slot["status"] for slot in row["slots"].values())
                if pid in pilot_rows:
                    token, original = pilot_rows[pid]
                    require(
                        (
                            wid,
                            row["lang"],
                            row["chapter"],
                            row["edition"],
                            row["sha"],
                            row["start"],
                            row["end"],
                            row["text"],
                        )
                        == tuple(original[k] for k in LOCATOR[1:])
                    )
                    paths[token] = filename + "?pilot=1#" + quote(pid, safe="")
            catalog.append(dict(**page["book"], file=filename, pids=pids))
            html = render(template, page)
            _publish(stage / filename, html)
            manifests[filename] = sha256(html.encode()).hexdigest()
        require(len(paths) == len(pilot_rows) and catalog)
        revision = pilot_review._digest(manifests)
        root = books / revision
        if root.exists():
            private(root)
            for file, digest in manifests.items():
                require(
                    sha256(
                        pilot_review._private_file(root / file, 32 * 1024**2)
                    ).hexdigest()
                    == digest
                )
        else:
            stage.rename(root)
    stats.update(
        works=len(catalog),
        visible=len(seen),
        withheld_sources=stats["total"] - len(seen),
        pilot_links=len(paths),
    )
    prefix = "books/" + revision + "/"
    index = render(
        Path(__file__).with_name("parallel_index.html").read_text(),
        dict(books=catalog, prefix=prefix, visible=len(seen)),
    )
    linked = dict(
        **deck,
        reader_sha256=revision,
        links={k: "../alignment/" + prefix + v for k, v in paths.items()},
    )
    linked_html = pilot_review.render(linked)
    _publish(directory / "index.html", index)
    _publish(home / "pilot/review-vi-linked.html", linked_html)
    _publish(
        directory / "reader.json",
        pilot_review._json(dict(revision=revision, files=manifests, summary=stats)),
    )
    return dict(stats)


def linked_view(home, deck):
    """Verify a linked grade export against its exact reader snapshot."""
    info = json.loads(
        pilot_review._private_file(home / "alignment/reader.json"),
        object_pairs_hook=pilot_review._unique,
    )
    require(info["revision"] == pilot_review._digest(info["files"]))
    raw = pilot_review._private_file(home / "pilot/review-vi-linked.html")
    page = json.loads(
        raw.decode().split('id="data">')[1].split("</script>")[0],
        object_pairs_hook=pilot_review._unique,
    )
    require(
        page["reader_sha256"] == info["revision"]
        and {k: v for k, v in page.items() if k not in {"reader_sha256", "links"}}
        == deck
    )
    require(raw == pilot_review.render(page).encode())
    _, rows = _original_deck(home)
    require(set(page["links"]) == {token for token, _ in rows.values()})
    checked = set()
    for pid, (token, span) in rows.items():
        filename = sha256(span["work_id"].encode()).hexdigest()[:20] + ".html"
        prefix = "books/" + info["revision"] + "/"
        require(
            page["links"][token]
            == "../alignment/" + prefix + filename + "?pilot=1#" + quote(pid, safe="")
        )
        if filename not in checked:
            require(
                sha256(
                    pilot_review._private_file(
                        home / "alignment" / prefix / filename, 32 * 1024**2
                    )
                ).hexdigest()
                == info["files"][filename]
            )
            checked.add(filename)
    return page


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    os.umask(0o077)
    sys.addaudithook(pilot_review._offline)
    try:
        from .parallel_corpus import iter_records

        home = home_dir()
        deck, by_pid = _original_deck(home)
        report = build(
            home,
            iter_records(home=home, release=True),
            _titles(),
            deck,
            by_pid,
        )
    except (OSError, KeyError, ValueError, TypeError, IndexError, RuntimeError):
        raise SystemExit(
            "Cannot verify the parallel index, source snapshots or private output paths."
        ) from None
    print(pilot_review._json(report))


if __name__ == "__main__":
    main()
