"""Generate a blinded, self-contained review and compare explicit grade exports."""

import argparse
from base64 import b64encode
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from .annotations import load_version
from .partner import home_dir

ALIASES = ("qwen4", "nemo")
ORIGINAL_SHA = "92054b6f70635eef0a521d5c7ce15d702015460b23b5ad0fd31383ca15e8d181"
PACKET_SHA = "bb43245ab28d875326f4ea01c29be4516665861727e613ce073fcb1eb1fe722a"
VI_SHA = "da108150c18211127b6393edc8875db5b87bb9039d9f5518b1f84f7ad9279fef"
VI_PAGE_SHA = "bb9bf38e92a6e9922c600f2c9848aa900bd54354ca20a56cc82c9532710abd28"
SLICES = (
    "vi",
    "zh-Hans",
    "en",
    "vi_to_hans",
    "hans_to_vi",
    "cross_work",
    "nuance",
    "structural",
    "ambiguous_negative",
)
SCHEMA = "knowgraph-calibration-1"


def _require(ok):
    if not ok:
        raise ValueError("Invalid or incomplete calibration input")


def _json(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def _digest(*values):
    return sha256(_json(values).encode()).hexdigest()


def _grade(v):
    return type(v) is int and 0 <= v <= 3


def _offline(event, args):
    if event in {
        "socket.connect",
        "socket.sendto",
        "socket.bind",
        "socket.getaddrinfo",
        "socket.gethostbyname",
        "socket.gethostbyaddr",
    }:
        raise PermissionError("Review is offline")


def agreement(pairs):
    """Pairwise-complete ordinal grades with linear distance weights."""
    all_pairs = list(pairs)
    _require(all(x is None or _grade(x) for pair in all_pairs for x in pair))
    valid = [(a, b) for a, b in all_pairs if a is not None and b is not None]
    n = len(valid)
    left = Counter(a for a, b in valid)
    right = Counter(b for a, b in valid)
    observed = sum(abs(a - b) for a, b in valid)
    expected = sum(
        abs(a - b) * na * nb for a, na in left.items() for b, nb in right.items()
    )
    return dict(
        total=len(all_pairs),
        paired=n,
        missing=len(all_pairs) - n,
        exact=sum(a == b for a, b in valid) / n if n else None,
        binary=sum((a >= 2) == (b >= 2) for a, b in valid) / n if n else None,
        weighted_kappa=1 - n * observed / expected if expected else None,
        grade_counts=[[valid.count((i, j)) for j in range(4)] for i in range(4)],
    )


def _votes(dataset, result, alias):
    _require(result["version"] == dataset["version"] and result["alias"] == alias)
    cases = {c["id"]: set(c["candidate_ids"]) for c in dataset["cases"]}
    statuses = {}
    grades = {}
    for row in result["results"]:
        cid = row["case_id"]
        status = row["status"]
        _require(
            cid in cases
            and cid not in statuses
            and status in ("ok", "abstain", "invalid")
        )
        statuses[cid] = status
        ratings = row["ratings"]
        _require(isinstance(ratings, list))
        if status != "ok":
            _require(not ratings)
            continue
        _require(type(row["unanswerable"]) is bool)
        _require(len(ratings) == len(cases[cid]))
        for rating in ratings:
            pid = rating["passage_id"]
            _require(
                rating["case_id"] == cid
                and pid in cases[cid]
                and (cid, pid) not in grades
            )
            _require(
                _grade(rating["grade"])
                and rating["unanswerable"] is row["unanswerable"]
            )
            grades[cid, pid] = rating
    _require(set(statuses) == set(cases))
    return grades, statuses


def _difference(a, b):
    if not a or not b:
        return "missing"
    if (a["grade"] >= 2) != (b["grade"] >= 2) or a["unanswerable"] != b["unanswerable"]:
        return "boundary"
    if a["grade"] != b["grade"]:
        return "ordinal"
    if any(a[k] != b[k] for k in ("authority", "translation", "wording")):
        return "attributes"
    return "consensus"


def _sample(dataset, differences):
    # At least one and at most two per slice. Aim for seven unanimous cases
    # and eight contrasts, prioritizing observed relevance-boundary conflicts.
    groups = {s: [] for s in SLICES}
    severity = {
        "consensus": 0,
        "attributes": 1,
        "ordinal": 2,
        "missing": 3,
        "boundary": 4,
    }
    cuts = {}
    for c in dataset["cases"]:
        cid = c["id"]
        groups[c["slice"]].append(cid)
        cuts[cid] = max(severity[differences[cid, p]] for p in c["candidate_ids"])
    states = {(0, 0): (0, ())}
    for rows in groups.values():
        rows.sort(key=lambda i: _digest(dataset["version"], i))
        next_states = {}
        for n in (1, 2):
            for chosen in combinations(rows, n):
                for (size, agree), (score, items) in states.items():
                    key = (size + n, agree + sum(cuts[i] == 0 for i in chosen))
                    value = score + sum(cuts[i] for i in chosen)
                    if key not in next_states or next_states[key][0] < value:
                        next_states[key] = (value, items + chosen)
        states = next_states
    options = [
        (abs(k - 7), -score, items)
        for (n, k), (score, items) in states.items()
        if n == 15
    ]
    _require(options)
    chosen = min(options)[2]
    return sorted(chosen, key=lambda i: _digest("case", dataset["version"], i)), cuts


def prepare(dataset, results):
    version = dataset["version"]
    cases = {c["id"]: c for c in dataset["cases"]}
    _require(len(cases) == len(dataset["cases"]) == 50 and not dataset["judgments"])
    _require(
        all(
            c["split"] == "diagnostic"
            and not c["approved"]
            and c["slice"] in SLICES
            and 3 <= len(c["candidate_ids"]) <= 5
            for c in cases.values()
        )
    )
    votes, status = zip(*[_votes(dataset, results[a], a) for a in ALIASES])
    keys = [(i, p) for i, c in cases.items() for p in c["candidate_ids"]]
    differences = {k: _difference(*(v.get(k) for v in votes)) for k in keys}
    chosen, cuts = _sample(dataset, differences)
    outcomes = ("consensus", "attributes", "ordinal", "missing", "boundary")
    spans = {s["passage_id"]: s for s in dataset["spans"]}
    cards = []
    lookup = {}
    for cid in chosen:
        c = cases[cid]
        passages = []
        for pid in sorted(
            c["candidate_ids"], key=lambda p: _digest("passage", version, cid, p)
        ):
            s = spans[pid]
            token = _digest("row", version, cid, pid)[:24]
            _require(token not in lookup)
            lookup[token] = (cid, pid)
            passages.append(
                dict(
                    id=token,
                    **{
                        k: s[k]
                        for k in ("text", "lang", "edition", "chapter_id", "work_id")
                    },
                )
            )
        cards.append(dict(query=c["query"], passages=passages))
    deck = {"schema": SCHEMA, "deck": _digest(SCHEMA, version, cards), "cards": cards}

    def stats(rows):
        return agreement(tuple(v.get(k, {}).get("grade") for v in votes) for k in rows)

    summary = {
        "version": version,
        "deck": deck["deck"],
        "cases": len(cases),
        "selected": len(chosen),
        "distribution": Counter(cases[k]["slice"] for k in chosen),
        "consensus": sum(cuts[k] == 0 for k in chosen),
        "case_triage": Counter(outcomes[level] for level in cuts.values()),
        "selected_triage": Counter(outcomes[cuts[k]] for k in chosen),
        "statuses": {a: Counter(s.values()) for a, s in zip(ALIASES, status)},
        "triage": Counter(differences.values()),
        "all": stats(keys),
        "selected_pairs": stats(lookup.values()),
        "by_slice": {
            s: stats(k for k in keys if cases[k[0]]["slice"] == s) for s in SLICES
        },
    }
    issues = [
        dict(case_id=i, passage_id=p, issue=d)
        for (i, p), d in differences.items()
        if d != "consensus"
    ]
    return deck, summary, lookup, votes, issues


def compare(export, deck, lookup, votes):
    translated = "vietnamese_sha256" in deck
    sourced = "sources_sha256" in deck
    linked = "reader_sha256" in deck
    keys = {"schema", "deck", "ratings"}
    if linked:
        keys.update(("reader_sha256", "parallel_ids"))
    if sourced:
        keys.update(("view", "vietnamese_sha256", "sources_sha256", "evidence"))
    elif translated:
        keys.update(("view", "vietnamese_sha256", "original_ids"))
    _require(type(export) is dict and set(export) == keys)
    _require(
        export["schema"] == SCHEMA
        and export["deck"] == deck["deck"]
        and type(export["ratings"]) is list
    )
    human = {}
    flags = set()
    for row in export["ratings"]:
        _require(type(row) is dict and set(row) == {"id", "grade", "flag"})
        token = row["id"]
        _require(isinstance(token, str) and token in lookup and token not in human)
        _require(
            type(row["flag"]) is bool and (_grade(row["grade"]) or row["grade"] is None)
        )
        human[token] = row["grade"]
        if row["flag"]:
            flags.add(token)
    _require(human.keys() == lookup.keys())
    ready = {k for k, v in human.items() if v is not None and k not in flags}
    result = dict(
        deck=deck["deck"],
        rated=len(ready),
        flagged=len(flags),
        unsure=sum(v is None for v in human.values()),
        withheld=len(lookup) - len(ready),
        comparisons={},
    )

    def compare_rows(ids):
        return {
            alias: agreement(
                (
                    human[t] if t in ready else None,
                    ratings.get(lookup[t], {}).get("grade"),
                )
                for t in ids
            )
            for alias, ratings in zip(ALIASES, votes, strict=True)
        }

    if sourced:
        from .review_sources import grouped_views

        if linked:
            viewed = export["parallel_ids"]
            _require(
                export["view"] == "vi-linked"
                and export["reader_sha256"] == deck["reader_sha256"]
                and type(viewed) is list
                and all(type(i) is str and i in lookup for i in viewed)
                and len(viewed) == len(set(viewed))
            )
            bases = grouped_views(dict(export, view="vi-sources"), deck)
            groups = {}
            for mode, tokens in bases.items():
                for token in tokens:
                    opened = token in viewed
                    _require(not opened or mode not in ("original", "vi"))
                    key = mode + "_parallel" if opened else mode
                    groups.setdefault(key, []).append(token)
            result.update(
                reader_sha256=deck["reader_sha256"], parallel_rows=len(viewed)
            )
        else:
            groups = grouped_views(export, deck)
        result.update(
            view=export["view"],
            vietnamese_sha256=deck["vietnamese_sha256"],
            sources_sha256=deck["sources_sha256"],
            comparisons_by_evidence={k: compare_rows(ids) for k, ids in groups.items()},
        )
        result.pop("comparisons")
    elif translated:
        ids = export["original_ids"]
        _require(
            export["view"] == "vi"
            and export["vietnamese_sha256"] == deck["vietnamese_sha256"]
            and type(ids) is list
            and all(type(i) is str and i in lookup for i in ids)
            and len(ids) == len(set(ids))
        )
        result.update(
            view="vi",
            vietnamese_sha256=deck["vietnamese_sha256"],
            original_rows=len(ids),
        )
        # Preserve grades imported from the original view as a separate comparison.
        if ids:
            result["original_comparisons"] = compare_rows(ids)
        result["comparisons"] = compare_rows(lookup.keys() - set(ids))
    else:
        result["comparisons"] = compare_rows(lookup)
    return result


def _private_file(path, limit=1024 * 1024):
    _require(
        path.resolve() == path
        and path.is_file()
        and path.stat().st_uid == os.getuid()
        and path.stat().st_mode & 0o077 == 0
        and path.stat().st_size <= limit
    )
    return path.read_bytes()


def vietnamese_view(folder, deck):
    source = _private_file(folder / "review.html")
    packet = _private_file(folder / "to-vi.json")
    raw = _private_file(folder / "vietnamese.json")
    meta = json.loads(
        _private_file(folder / "vietnamese.meta.json"), object_pairs_hook=_unique
    )
    digest = sha256(raw).hexdigest()
    _require(
        sha256(source).hexdigest() == meta["original_sha256"] == ORIGINAL_SHA
        and source == render(deck).encode()
        and meta["deck"] == deck["deck"]
        and sha256(packet).hexdigest() == meta["packet_sha256"] == PACKET_SHA
        and meta["vietnamese_sha256"] == digest == VI_SHA
        and meta["translated"] == 50
        and meta["unchanged"] == 25
    )
    originals = json.loads(packet, object_pairs_hook=_unique)
    localized = json.loads(raw, object_pairs_hook=_unique)
    _require(
        type(localized) is dict
        and type(originals) is dict
        and len(originals) == 50
        and len(localized) == 75
        and originals.keys() <= localized.keys()
    )
    out = deepcopy(deck)
    out["vietnamese_sha256"] = digest

    def localize(key, row, field):
        text = localized.pop(key)
        _require(
            type(text) is str
            and text.strip()
            and not re.search(
                r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af\u202a-\u202e\u2066-\u2069\x00-\x08\x0b-\x1f]",
                text,
            )
        )
        if key not in originals:
            _require(text == row[field])
        else:
            _require(
                row[field] == originals[key]
                and row[field] != text
                and re.search(
                    r"[àáảạãâầấẩậẫăằắẳặẵèéẻẹẽêềếểệễìíỉịĩòóỏọõôồốổộỗơờớởợỡùúủụũưừứửựữỳýỷỵỹđ]",
                    text,
                    re.I,
                )
            )
            row["original_" + field] = row[field]
            row[field] = text

    for i, card in enumerate(out["cards"]):
        localize(f"q{i}", card, "query")
        for j, p in enumerate(card["passages"]):
            key = f"p{i}_{j}"
            _require((p["lang"] == "vi") == (key not in originals))
            localize(key, p, "text")
    _require(not localized)
    return out


def render(deck):
    page = Path(__file__).with_name("pilot_review.html").read_text()
    # Compile only the selected view before hashing the local CSS and JS. The
    # original standalone page must remain byte-identical for pinned replays.
    modes = {"base"}
    if "vietnamese_sha256" in deck:
        modes = {"vi", "sources" if "sources_sha256" in deck else "aid"}
    if "sources" in modes:
        modes.add("linked" if "reader_sha256" in deck else "unlinked")
    page = re.sub(
        r"<!--(vi|base|aid|sources|linked|unlinked)-->\n(.*?)<!--/\1-->\n",
        lambda m: m[2] if m[1] in modes else "",
        page,
        flags=re.S,
    )
    for tag in ("script", "style"):
        block = page.split("<" + tag + ">")[1].split("</" + tag + ">")[0]
        digest = b64encode(sha256(block.encode()).digest()).decode()
        page = page.replace("%%" + tag + "%%", digest)
    return page.replace(
        "%%data%%",
        _json(deck)
        .replace("&", r"\u0026")
        .replace("<", r"\u003c")
        .replace(">", r"\u003e"),
    )


def _write(path, text):
    _require(not path.is_symlink())
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        source = Path(tmp) / "data"
        with source.open("x", encoding="utf-8") as f:
            f.write(text)
        source.chmod(0o600)
        source.replace(path)


def _unique(pairs):
    _require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def source_view(home, deck, data, lookup):
    from .review_sources import checked_view

    folder = home / "pilot"
    aid = vietnamese_view(folder, deck)
    page = _private_file(folder / "review-vi.html")
    _require(sha256(page).hexdigest() == VI_PAGE_SHA and page == render(aid).encode())
    return checked_view(home, aid, data["spans"], lookup)


def run(home, ratings=None, *, vi=False, vi_sources=False):
    from .pilot_judge import load_result, MODELS

    folder = home / "pilot"
    _require(
        folder.resolve() == folder
        and folder.is_dir()
        and folder.stat().st_uid == os.getuid()
        and folder.stat().st_mode & 0o077 == 0
    )
    current = folder / "version.txt"
    _require(not current.is_symlink() and current.is_file())
    version = current.read_text().strip()
    _require(re.fullmatch("[a-f0-9]{64}", version))
    data = load_version(home / "annotations" / version)
    _require(data["verified_registry"] is True)
    results = {a: load_result(home, version, a) for a in ALIASES}
    _require(
        all(results[a]["model"] == MODELS[a] for a in ALIASES)
        and len({MODELS[a] for a in ALIASES}) == 2
    )
    deck, summary, lookup, votes, issues = prepare(data, results)
    if vi_sources:
        _require(not vi and ratings is None)
        page = render(source_view(home, deck, data, lookup))
        _write(folder / "review-vi-sources.html", page)
        return summary
    if vi:
        _require(ratings is None)
        page = render(vietnamese_view(folder, deck))
        path = folder / "review-vi.html"
        if path.exists():
            _require(_private_file(path) == page.encode())
        else:
            _write(path, page)
        return summary
    if ratings is not None:
        path = ratings.expanduser().absolute()
        _require(
            path.resolve() == path
            and path.is_file()
            and path.stat().st_size <= 128 * 1024
        )
        export = json.loads(path.read_text(), object_pairs_hook=_unique)
        if type(export) is dict and export.get("view") == "vi":
            deck = vietnamese_view(folder, deck)
        elif type(export) is dict and export.get("view") in ("vi-sources", "vi-linked"):
            deck = source_view(home, deck, data, lookup)
            if export["view"] == "vi-linked":
                from .parallel_reader import linked_view

                deck = linked_view(home, deck)
        result = compare(export, deck, lookup, votes)
        dest = folder / ("comparison-" + _digest(export)[:24] + ".json")
        _write(dest, _json(result))
        return result
    _write(folder / "triage.json", _json(dict(version=version, issues=issues)))
    _write(folder / "agreement.json", _json(summary))
    path = folder / "review.html"
    page = render(deck)
    if path.exists():
        _require(_private_file(path) == page.encode())
    else:
        _write(path, page)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--vi-sources",
        action="store_true",
        help="Show checked Vietnamese editions and mark unresolved matches",
    )
    mode.add_argument(
        "--vi",
        action="store_true",
        help="Build the Vietnamese reading aid without changing the original review",
    )
    mode.add_argument(
        "--ratings",
        type=Path,
        help="Compare a completed private grade export without approving any evidence",
    )
    args = parser.parse_args()
    os.umask(0o077)
    sys.addaudithook(_offline)
    try:
        if args.vi_sources:
            summary = run(home_dir(), vi_sources=True)
        else:
            summary = (
                run(home_dir(), vi=True) if args.vi else run(home_dir(), args.ratings)
            )
    except (ValueError, KeyError, OSError, TypeError, IndexError, RecursionError):
        parser.error("Cannot verify the pilot data, model results or grade export.")
    if args.ratings is None:
        # Keep the public launch path blind even for very small categories.
        print(
            _json(
                {
                    "cases": summary["selected"],
                    "passages": summary["selected_pairs"]["total"],
                    "file": "pilot/review-vi-sources.html"
                    if args.vi_sources
                    else ("pilot/review-vi.html" if args.vi else "pilot/review.html"),
                }
            )
        )
    else:
        print(_json(summary))


if __name__ == "__main__":
    main()
