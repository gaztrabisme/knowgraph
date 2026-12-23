"""Render the audited sentence proposal set as a private, offline experiment."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

from . import edition_recovery as recovery
from . import parallel_reader as shelf
from .pilot_review import _offline, _json, _private_file
from .partner import home_dir, simplified

LANGS = shelf.LANGS
require = shelf.require
INVENTORY = "13579ace094abf3b272b78d637bee4b33ed89f0a4d603b728e0174f25d703b13"
STATUS = {
    **shelf.REASONS,
    "partial": shelf.REASONS["partial"] | {"cross_work_overlap"},
    "withheld": shelf.REASONS["withheld"]
    | {"prior_review", "independent_review", "small_clip"},
    "uncertain": shelf.REASONS["uncertain"]
    | {
        "chapter_boundary",
        "precision_gate",
        "structure_or_fragment",
        "no_usable_units",
    },
}


def url_for(wid):
    return sha256(wid.encode()).hexdigest()[:20] + ".html"


def source_key(s):
    return tuple(
        s[k]
        for k in (
            "work_id",
            "lang",
            "edition",
            "chapter_id",
            "source_sha256",
            "provenance",
            "url",
        )
    )


def unit_key(s):
    return (*source_key(s), s["start_offset"], s["end_offset"], s["text"], s["kind"])


def span(s, editions):
    a, b = s["start_offset"], s["end_offset"]
    require(
        type(a) is int
        and type(b) is int
        and 0 <= a < b
        and b - a == len(s["text"])
        and s["text"].strip()
    )
    require(s["lang"] in LANGS and re.fullmatch("[0-9a-f]{64}", s["source_sha256"]))
    require(simplified(s["text"]))
    if s["recovered"]:
        original = editions[s["work_id"]]
        require(
            source_key(s) == source_key(original) and s["text"] == original["text"][a:b]
        )
    else:
        require(not s["provenance"] and not s["url"])


def links(s, lang, slot):
    state, reason = slot["status"], slot["reason"]
    cross = slot["cross_work"]
    require(
        reason in STATUS.get(state, set())
        and slot["certified"] is False
        and cross is (reason == "cross_work_overlap")
    )
    targets = slot["targets"]
    require(
        len(targets) == len(slot["evidence"]) <= 3
        and bool(targets) == (state in ("proposed", "partial"))
    )
    ids = []
    dates = set()
    for t, edge in zip(targets, slot["evidence"], strict=True):
        uid = t["unit_id"]
        require(
            edge["target_id"] == uid
            and uid not in ids
            and t["lang"] == lang
            and edge["unit_id"] == s["unit_id"]
        )
        require((t["work_id"] != s["work_id"]) == cross and t["lang"] != s["lang"])
        if cross:
            c = edge.get("comparison", {})
            chapter, writing = (s, t) if t["lang"] == "vi" else (t, s)
            require(
                writing["lang"] == "vi"
                and c.get("standalone_id") == writing["work_id"]
                and all(
                    c.get(k) == chapter[k] for k in ("work_id", "lang", "chapter_id")
                )
                and re.fullmatch(r"\d{4}-\d{2}-\d{2}", c.get("event_date", ""))
            )
            dates.add(c["event_date"])
        ids.append(uid)
    require(len(dates) <= 1)
    return dict(
        status=state,
        reason=reason,
        cross_work=cross,
        targets=ids,
        **({"event": dates.pop()} if dates else {}),
    )


def work(wid, unit_rows, passage_rows, titles, editions, rescue, stats):
    names = {
        k: titles[wid][k]
        for k in LANGS
        if titles[wid].get(k) and simplified(titles[wid][k])
    }
    title = next(iter(names.values()), wid)
    metas = []
    ids = {}
    units = []
    passages = []
    external = {}
    counts = Counter()
    sources = {}
    needed = {}

    def meta(s):
        key = source_key(s)
        if key not in ids:
            require(simplified(" ".join(v for v in key if v)))
            ids[key] = len(metas)
            t = titles[s["work_id"]]
            label = next(
                (t[k] for k in LANGS if t.get(k) and simplified(t[k])), s["work_id"]
            )
            metas.append(
                dict(
                    work=s["work_id"],
                    name=label,
                    lang=s["lang"],
                    edition=s["edition"],
                    chapter=s["chapter_id"],
                    sha=s["source_sha256"],
                    provenance=s["provenance"],
                    url=s["url"],
                )
            )
        return ids[key]

    def unit(s):
        span(s, editions)
        require(
            re.fullmatch("s-[a-f0-9]{24}", s["unit_id"])
            and s["kind"]
            in ("prose", "question", "answer", "verse", "heading", "blank")
        )
        return dict(
            id=s["unit_id"],
            meta=meta(s),
            start=s["start_offset"],
            end=s["end_offset"],
            text=s["text"],
            kind=s["kind"],
        )

    for row in unit_rows:
        s = row["source"]
        uid = s["unit_id"]
        require(
            s["work_id"] == wid
            and uid not in sources
            and set(row["slots"]) == set(LANGS) - {s["lang"]}
        )
        sources[uid] = s
        counts[s["lang"]] += 1
        record = unit(s)
        record["slots"] = {}
        for lang, slot in row["slots"].items():
            link = links(s, lang, slot)
            require(link["reason"] != "small_clip")
            record["slots"][lang] = link
            stats[link["status"]] += 1
            for t in slot["targets"]:
                target = t["unit_id"]
                if link["cross_work"]:
                    if target not in external:
                        external[target] = dict(**unit(t), file=url_for(t["work_id"]))
                    require(
                        external[target]["text"] == t["text"]
                        and metas[external[target]["meta"]] == metas[meta(t)]
                    )
                    stats["cross_links"] += 1
                else:
                    require(unit_key(needed.setdefault(target, t)) == unit_key(t))
        units.append(record)
    require(units)
    for uid, t in needed.items():
        require(unit_key(sources[uid]) == unit_key(t))
    by_id = {u["id"]: u for u in units}
    covered = set()
    pids = set()
    for row in passage_rows:
        s = row["source"]
        if not s["eligible"]:
            require(s["text"] is None and not row["units"])
            stats["script_held"] += 1
            continue
        span(s, editions)
        pid = shelf.text(s["passage_id"])
        require(pid not in pids and s["work_id"] == wid and row["units"])
        pids.add(pid)
        title_hint = s.get("title")
        part = dict(
            id=pid,
            meta=meta(s),
            start=s["start_offset"],
            end=s["end_offset"],
            title=title_hint if title_hint and simplified(title_hint) else "",
            text=s["text"],
            clips=[],
        )
        for clip in row["units"]:
            u = clip["source"]
            uid = u["unit_id"]
            a = clip["clip_start"]
            b = clip["clip_end"]
            require(
                unit_key(u) == unit_key(sources[uid]) and source_key(u) == source_key(s)
            )
            require(
                a == max(part["start"], u["start_offset"])
                and b == min(part["end"], u["end_offset"])
                and a < b
            )
            require(
                part["text"][a - part["start"] : b - part["start"]]
                == u["text"][a - u["start_offset"] : b - u["start_offset"]]
            )
            full = by_id[uid]["slots"]
            views = {lang: links(u, lang, slot) for lang, slot in clip["slots"].items()}
            small = bool(views) and all(
                x["reason"] == "small_clip" for x in views.values()
            )
            require(views == full or (small and set(views) == set(full)))
            require(not small or a != u["start_offset"] or b != u["end_offset"])
            part["clips"].append([uid, a, b, small])
            stats["small_clips"] += int(small)
            covered.add(uid)
        if pid in sources:
            require(
                s["recovered"]
                and part["clips"] == [[pid, part["start"], part["end"], False]]
            )
        passages.append(part)
    require(covered == set(sources))
    info = dict(
        id=wid,
        title=title,
        titles=names,
        counts=counts,
        file=url_for(wid),
        recovered=editions.get(wid, {}).get("provenance"),
    )
    supplement = None
    if wid in editions:
        original = editions[wid]
        require(simplified(original["text"]))
        evidence = original.get("evidence", {})
        supplement = dict(
            text=original["text"],
            sha=original["source_sha256"],
            url=original["url"],
            raw=evidence.get("raw_sha256"),
            pages=evidence.get("pages"),
            date=evidence.get("date"),
            mode=evidence.get("boundaries"),
        )
    return dict(
        book=info,
        meta=metas,
        units=units,
        passages=passages,
        external=list(external.values()),
        supplement=supplement,
        rescue=rescue if rescue and rescue["work_id"] == wid else None,
    )


def companion(deck, destinations, revision):
    """Show only the existing Vietnamese reading prompts and short aids."""
    cards = []
    seen = set()
    require(len(deck["cards"]) == 15 and re.fullmatch("[a-f0-9]{64}", revision))
    for card in deck["cards"]:
        items = []
        require(len(card["passages"]) == 4)
        for number, p in enumerate(card["passages"], 1):
            token = p["id"]
            require(token not in seen)
            seen.add(token)
            name, pid = destinations[token]
            require(
                name == url_for(p["work_id"])
                and p["basis"] in ("native", "matched", "variant", "machine")
                and p["lang"] in LANGS
            )
            text = " ".join(p["text"].split())
            sample = text[:94]
            if len(text) > 94:
                sample = (sample.rsplit(" ", 1)[0] or sample) + "…"
            href = "books/" + revision + "/" + name + "?pilot=1#" + quote(pid, safe="")
            items.append(
                dict(
                    number=number,
                    lang=p["lang"],
                    basis=p["basis"],
                    preview=shelf.text(sample),
                    href=href,
                )
            )
        cards.append(dict(query=shelf.text(card["query"]), items=items))
    require(len(seen) == len(destinations) == 60)
    return shelf.render(
        Path(__file__).with_name("sentence_reader_pilot.html").read_text(),
        dict(revision=revision, cards=cards),
    )


def build(home, unit_stream, passage_stream, titles, editions, rescue, *, pilot=None):
    directory = shelf.private(home / "sentences")
    books = shelf.private(directory / "books")
    stats = Counter()
    template = Path(__file__).with_name("sentence_reader_book.html").read_text()
    catalog = []
    files = {}
    identities = {}

    expected = {}
    destinations = {}
    originals = pilot[1] if pilot else {}

    def batches(stream):
        return groupby(stream, key=lambda r: r["source"]["work_id"])

    with TemporaryDirectory(dir=books) as tmp:
        for (wid, batch), (pid, parts) in zip(
            batches(unit_stream), batches(passage_stream), strict=True
        ):
            require(wid == pid)
            page = work(wid, batch, parts, titles, editions, rescue, stats)
            info = page["book"]
            name = info["file"]
            require(name not in files)
            starts = {}
            short = []
            pids = []
            for u in page["units"]:
                uid = u["id"]
                require(uid not in identities)
                m = page["meta"][u["meta"]]
                starts.setdefault(m["lang"], uid)
                short.append(uid[2:])
                identities[uid] = _fingerprint(u, m)
            for row in page["passages"]:
                if row["id"] in originals:
                    token, source = originals[row["id"]]
                    m = page["meta"][row["meta"]]
                    require(
                        token not in destinations
                        and (
                            wid,
                            m["lang"],
                            m["chapter"],
                            m["edition"],
                            m["sha"],
                            row["start"],
                            row["end"],
                            row["text"],
                        )
                        == tuple(source[k] for k in shelf.LOCATOR[1:])
                    )
                    destinations[token] = (name, row["id"])
                if not row["id"].startswith("s-"):
                    pids.append(row["id"])
                else:
                    require(info["recovered"] and row["id"] in identities)
            for t in page["external"]:
                fp = _fingerprint(t, page["meta"][t["meta"]])
                require(expected.setdefault(t["id"], fp) == fp)
            stats.update(
                works=1, units=len(page["units"]), passages=len(page["passages"])
            )
            catalog.append(
                dict(
                    **info,
                    pids=pids,
                    keys="".join(short),
                    starts=starts,
                    rescue=bool(page["rescue"]),
                )
            )
            html = shelf.render(template, page)
            path = Path(tmp) / name
            shelf._publish(path, html)
            files[name] = sha256(html.encode()).hexdigest()
        require(files and all(identities.get(k) == v for k, v in expected.items()))
        require(not rescue or any(w["rescue"] for w in catalog))
        revision = sha256(_json(files).encode()).hexdigest()
        prompt_page = companion(pilot[0], destinations, revision) if pilot else None
        root = books / revision
        if root.exists():
            shelf.private(root)
            for f, sha in files.items():
                require(
                    sha256(_private_file(root / f, 96 * 1024**2)).hexdigest() == sha
                )
        else:
            Path(tmp).rename(root)
    index = shelf.render(
        Path(__file__).with_name("sentence_reader_index.html").read_text(),
        dict(
            books=catalog, prefix=f"books/{revision}/", stats=stats, pilot=bool(pilot)
        ),
    )
    if prompt_page:
        shelf._publish(directory / "pilot.html", prompt_page)
    shelf._publish(directory / "index.html", index)
    shelf._publish(
        directory / "reader.json",
        _json(dict(revision=revision, files=files, summary=stats)),
    )
    return stats


def _fingerprint(u, m):
    return sha256(
        _json([m, u["id"], u["start"], u["end"], u["kind"], u["text"]]).encode()
    ).digest()


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.addaudithook(_offline)
    os.umask(0o077)
    from .sentence_align import iter_units, iter_records

    try:
        home = home_dir()
        editions = {r["work_id"]: r for r in recovery.iter_editions(home=home)}
        for rec in json.loads(
            recovery.checked(home / "sentences/recovery/editions.json", recovery.DIGEST)
        ):
            if rec["status"] == "available":
                editions[rec["work_id"]]["evidence"] = rec["evidence"]
        rescue = json.loads(
            recovery.checked(home / "sentences/recovery/inventory.json", INVENTORY)
        )["rescue"]
        stats = build(
            home,
            iter_units(home=home, release=True),
            iter_records(home=home, release=True),
            shelf._titles(),
            editions,
            rescue,
            pilot=shelf._original_deck(home),
        )
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, IndexError):
        raise SystemExit(
            "Could not verify the released sentence evidence and private paths."
        ) from None
    print(_json(stats))


if __name__ == "__main__":
    main()
