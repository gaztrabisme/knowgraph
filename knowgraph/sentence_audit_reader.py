"""Validate the actual local reader bytes and every visible choice off the scoring path."""

from base64 import b64encode
from collections import Counter, defaultdict
from hashlib import sha256
import re

from . import annotations as ann, alignment_check as check, parallel_audit as old
from .partner import simplified
from .parallel_audit import require
from .sentence_audit_recovery import INVENTORY, MANIFEST


def _page(raw):
    text = raw.decode()
    for tag in ("style", "script"):
        (content,) = re.findall("<" + tag + ">(.*?)</" + tag + ">", text, re.S)
        signature = b64encode(sha256(content.encode()).digest()).decode()
        require(f"{tag}-src 'sha256-{signature}'" in text, "Page policy mismatch")
    require(
        all(k + " 'none'" in text for k in ("connect-src", "form-action", "base-uri")),
        "Unrestricted page",
    )
    require(
        text.count("<script") == 2
        and not re.search(
            r"\bsrc\s*=|\bhref\s*=\s*[\x22\x27](?:https?:|javascript:)|\beval\(|new Function\(|\blocalStorage|\bindexedDB|\bXMLHttpRequest|\bWebSocket|\bsendBeacon",
            text,
        ),
        "Unexpected browser capability",
    )
    return old._payload(raw, True)


def browser(home, docs, units, membership, visible, edges, slots, texts):
    from .sentence_audit import file_digest, interval, identity, _slice

    root = home / "sentences"
    inventory = check._json(root / "recovery/inventory.json", INVENTORY)
    appendix = inventory["rescue"]
    rescued = {
        (r["work_id"], r["lang"]): r
        for r in check._json(root / "recovery/editions.json", MANIFEST)
        if r["status"] == "available"
    }
    registry = check._json(ann.SOURCE / "philosophy/works.json", old.REGISTRY_SHA256)
    names = {r["work_id"]: r["titles"] for r in registry["works"]}
    index_hash = file_digest(root / "index.html")
    index = _page(check._read(root / "index.html", index_hash))
    files = check._json(root / "reader.json")
    rev = files["revision"]
    require(
        rev == ann._digest(files["files"])
        and index["prefix"] == "books/" + rev + "/"
        and files["summary"] == index["stats"],
        "Reader manifest mismatch",
    )

    def page(wid):
        return sha256(wid.encode()).hexdigest()[:20] + ".html"

    books = {r["work_id"] for r in units.values()}
    require(
        {b["id"] for b in index["books"]} == books
        and len(books) == len(index["books"])
        and set(files["files"]) == {page(w) for w in books},
        "Missing work",
    )
    clips = defaultdict(list)
    for pid, u, x, y in membership:
        clips[pid].append([u, x, y, pid not in visible.get(u, ())])
    links = defaultdict(list)
    for u, v in edges:
        links[u, units[v]["lang"]].append(v)
    seen = set()
    pids = set()
    cross = set()
    for book in index["books"]:
        wid = book["id"]
        name = page(wid)
        filepath = root / "books" / rev / name
        require(
            file_digest(filepath) == files["files"][name] and book["file"] == name,
            "Changed reader page",
        )
        raw = check._read(filepath, files["files"][name])
        payload = _page(raw)
        require(
            payload.keys()
            == {"book", "units", "meta", "passages", "external", "rescue", "supplement"}
            and all(book[k] == v for k, v in payload["book"].items()),
            "Unexpected payload",
        )
        require(
            payload["rescue"] == (appendix if wid == appendix["work_id"] else None)
            and book["rescue"] is bool(payload["rescue"]),
            "Unbound supplement",
        )
        expected_body = None
        if (wid, "vi") in rescued:
            row = rescued[wid, "vi"]
            item = row["evidence"]
            expected_body = dict(
                text=texts[identity(row)],
                sha=row["source_sha256"],
                url=row["url"],
                raw=item["raw_sha256"],
                pages=item.get("pages"),
                date=item.get("date"),
                mode=item["boundaries"],
            )
        require(payload["supplement"] == expected_body, "Incorrect restored edition")
        titles = {
            k: v
            for k, v in names[wid].items()
            if k in old.LANGS and v and simplified(v)
        }
        require(
            book["titles"] == titles
            and book["title"] in {*titles.values(), wid}
            and book["recovered"] == rescued.get((wid, "vi"), {}).get("provenance"),
            "Publication names",
        )
        ids = []
        orig = []
        counts = Counter()
        starts = {}
        expected = set()

        def compare(s, d):
            m = payload["meta"][s["meta"]]
            kind = rescued.get((d["work_id"], d["lang"]), {})
            require(
                (m["work"], m["lang"], m["sha"], m["edition"], m["chapter"])
                == (
                    d["work_id"],
                    d["lang"],
                    d["source_sha256"],
                    d["edition"],
                    d["chapter_id"],
                ),
                "Reader metadata",
            )
            require(
                m["provenance"] == kind.get("provenance")
                and m["url"] == kind.get("url")
                and simplified(m["name"])
                and m["name"] in {*names[d["work_id"]].values(), d["work_id"]},
                "Reader attribution",
            )
            require(
                (s["start"], s["end"]) == interval(d) and s["text"] == _slice(d, texts),
                "Altered displayed source",
            )

        for s in payload["units"]:
            u = s["id"]
            d = units[u]
            lang = d["lang"]
            require(
                u not in seen
                and d["work_id"] == wid
                and s["kind"] == d["kind"]
                and s["slots"].keys() == old.LANGS - {lang},
                "Unit identity",
            )
            seen.add(u)
            ids.append(u)
            counts[lang] += 1
            starts.setdefault(lang, u)
            compare(s, d)
            for target, r in s["slots"].items():
                status, reason = slots[u, target]
                targets = sorted(
                    links.get((u, target), ()), key=lambda v: interval(units[v])
                )
                require(
                    r
                    == dict(
                        status=status,
                        reason=reason,
                        targets=targets,
                        cross_work=reason == "cross_work_overlap",
                        **(
                            {"event": edges[u, targets[0]]["comparison"]["event_date"]}
                            if reason == "cross_work_overlap"
                            else {}
                        ),
                    ),
                    "Additional browser target",
                )
                expected.update(v for v in targets if units[v]["work_id"] != wid)
        require(
            book["keys"] == "".join(k[2:] for k in ids)
            and book["starts"] == starts
            and book["counts"] == counts,
            "Reader ID mismatch",
        )
        external = payload["external"]
        require(
            len(external) == len(expected) and {s["id"] for s in external} == expected,
            "Missing cross-publication",
        )
        for s in external:
            d = units[s["id"]]
            compare(s, d)
            require(
                s["file"] == page(d["work_id"]) and s["kind"] == d["kind"],
                "Wrong cross-publication page",
            )
            cross.add(s["id"])
        for s in payload["passages"]:
            pid = s["id"]
            d = docs[pid]
            require(
                pid not in pids
                and d["eligible"]
                and d["work_id"] == wid
                and s["clips"] == sorted(clips[pid], key=lambda v: v[1])
                and simplified(s["title"]),
                "Bad passage display",
            )
            if pid not in units:
                orig.append(pid)
            pids.add(pid)
            compare(s, d)
        require(orig == book["pids"], "Outdated passage navigation")
    require(
        seen == units.keys() and pids == {k for k, r in docs.items() if r["eligible"]},
        "Reader omits visible evidence",
    )
    require(
        file_digest(root / "index.html") == index_hash, "Reader changed during audit"
    )
    require(index.get("pilot") is True, "Missing read-only pilot")
    pilot_hash = file_digest(root / "pilot.html")
    pilot = _page(check._read(root / "pilot.html", pilot_hash))
    pilot_links = pilot_check(home, pilot, rev, pids)
    return dict(
        pilot_links=pilot_links,
        pilot_sha256=pilot_hash,
        revision=rev,
        index_sha256=index_hash,
        works=len(books),
        units=len(seen),
        passages=len(pids),
        distinct_external_units=len(cross),
    )


def pilot_check(home, pilot, rev, pids):
    from urllib.parse import quote
    from .parallel_reader import PILOT_SHA

    original = check._originals(home)
    deck = old._payload(check._read(home / "pilot/review-vi-sources.html", PILOT_SHA))
    expected = []
    links = set()
    for i, c in enumerate(deck["cards"]):
        items = []
        for j, d in enumerate(c["passages"]):
            ref = original[f"p{i}_{j}"]
            pid = ref["passage_id"]
            require(
                pid in pids
                and ref["lang"] == d["lang"]
                and ref["text"] == d.get("original_text", d["text"]),
                "Detached pilot item",
            )
            path = sha256(ref["work_id"].encode()).hexdigest()[:20] + ".html"
            href = f"books/{rev}/{path}?pilot=1#" + quote(pid, safe="")
            links.add(href)
            caption = " ".join(d["text"].split())
            preview = (
                caption
                if len(caption) <= 94
                else (caption[:94].rpartition(" ")[0] or caption[:94]) + "…"
            )
            items.append(
                dict(
                    number=j + 1,
                    lang=ref["lang"],
                    basis=d["basis"],
                    preview=preview,
                    href=href,
                )
            )
        expected.append(dict(query=c["query"], items=items))
    require(
        pilot == dict(cards=expected, revision=rev) and len(links) == 60,
        "Pilot page mismatch",
    )
    return len(links)
