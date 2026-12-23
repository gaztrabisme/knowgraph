"""Private, offline, blinded candidate review. Never writes to the study index."""

from __future__ import annotations

import argparse
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata

from .partner import home_dir, simplified
from .recall import FROZEN
from .store import database, LANGUAGES

HISTORICAL = "c1bd318b1796582f8260047f5f972d2c2436bd94baf3ef9c83652b43bd834444"
PILOT = "c17d1721f1e1b122693f77d033ef1e0a1fb460234e72bba10b9ca12fb11d51e7"
REPORT = "d1af305f46d538319e89e1d553eeb8bf4850ddbc3af961df593fe83cc50af8e5"
FIELDS = ("grade", "wording", "translation", "authority", "unanswerable")
SPLITS = {"diagnostic", "train", "dev", "test"}
SOURCE = Path(__file__).resolve().parents[2] / "knowledge-base/data"


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _bytes(item):
    return json.dumps(
        item, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
    ).encode()


def _digest(item):
    return sha256(_bytes(item)).hexdigest()


def _norm(text):
    _check(isinstance(text, str) and text.strip(), "Missing annotation value")
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _identifier(value):
    return isinstance(value, str) and bool(
        re.fullmatch("[a-z0-9][a-z0-9_.-]{0,63}", value)
    )


def _read(path):
    path = Path(path).absolute()
    _check(
        path.resolve() == path
        and path.is_file()
        and path.stat().st_size <= 128 * 1024**2,
        "Unsafe input",
    )
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as fh:
        return fh.read()


def _check_splits(cases, spans):
    slots = {}
    intervals = defaultdict(set)

    def bind(kind, value, split):
        _check(slots.setdefault((kind, value), split) == split, "Cross-split overlap")

    for case in cases:
        split = case["split"]
        _check(split in SPLITS, "Unknown split")
        if case.get("legacy") or case["id"].startswith("diag-"):
            _check(split == "diagnostic", "Historical case cannot be held out")
        if case["id"].startswith("pilot-") or case.get("family") == "pilot-calibration":
            _check(split == "diagnostic", "Pilot case cannot be held out")
        for key in ("family", "concept", "query"):
            bind(key, _norm(case[key]), split)
        ids = case["candidate_ids"]
        _check(
            isinstance(ids, list) and ids and len(set(ids)) == len(ids),
            "Empty or duplicate candidates",
        )
        _check(set(case.get("shortlist", [])) <= set(ids), "Unknown priority span")
        for pid in ids:
            _check(pid in spans, "Unknown span")
            span = spans[pid]
            _check(case["language_filter"] in (None, span["lang"]), "Filter mismatch")
            bind("pid", pid, split)
            bind("text", sha256(_norm(span["text"]).encode()).digest(), split)
            intervals[span["source_sha256"]].add(
                (span["start_offset"], span["end_offset"], split)
            )
    for ranges in intervals.values():
        stop = {}
        for start, end, split in sorted(ranges):
            _check(
                not any(e > start for k, e in stop.items() if k != split),
                "Overlapping source boundaries",
            )
            stop[split] = max(stop.get(split, 0), end)


def _decision(case, judgments):
    """A case is either fully reviewed or withheld, never treated as all negatives."""
    by_pid = defaultdict(dict)
    for j in judgments:
        if j["case_id"] == case["id"]:
            by_pid[j["passage_id"]][j["reviewer"]] = j
    final = {}
    if case["split"] == "test":
        reviewers = set.intersection(
            *(set(by_pid[pid]) for pid in case["candidate_ids"])
        )
        if len(reviewers) < 2:
            return {}
    for pid in case["candidate_ids"]:
        votes = by_pid[pid]
        if not votes or (case["split"] == "test" and len(votes) < 2):
            return {}
        if len(votes) == 1 and "owner" not in votes:
            return {}
        agree = len({tuple(j[k] for k in FIELDS) for j in votes.values()}) == 1
        if not agree and (case.get("adjudicator") != "owner" or "owner" not in votes):
            return {}
        winner = votes.get("owner") or next(iter(votes.values()))
        final[pid] = winner
    unanswerable = case.get("unanswerable")
    if type(unanswerable) is not bool or any(
        j["unanswerable"] != unanswerable for j in final.values()
    ):
        return {}
    if unanswerable and any(j["grade"] >= 2 for j in final.values()):
        return {}
    return final


def resolved(dataset, case_id):
    case = next((c for c in dataset["cases"] if c["id"] == case_id), None)
    if not case or case.get("approved") is not True:
        return {}
    return _decision(case, dataset["judgments"])


def validate(dataset):
    """Validate a private bundle, including case-level reviewer independence."""
    cases = {x["id"]: x for x in dataset["cases"]}
    spans = {x["passage_id"]: x for x in dataset["spans"]}
    _check(len(cases) == len(dataset["cases"]) and cases, "Duplicate or missing cases")
    _check(len(spans) == len(dataset["spans"]) and spans, "Duplicate or missing spans")
    if dataset.get("coverage"):
        _check(
            dataset["coverage"] == "shortlist_only"
            and all(
                c["split"] == "diagnostic" and c.get("shortlist") == c["candidate_ids"]
                for c in cases.values()
            ),
            "Truncated pool is diagnostic only",
        )
    _check(not set(dataset.get("held_ids", [])) & spans.keys(), "Withheld candidate")
    seen = set()
    for pid, x in spans.items():
        for field in ("passage_id", "edition", "chapter_id", "work_id", "text"):
            _norm(x[field])
        a, b = x["start_offset"], x["end_offset"]
        _check(
            type(a) is int
            and type(b) is int
            and 0 <= a < b
            and b - a == len(x["text"]),
            "Invalid passage offsets",
        )
        _check(
            re.fullmatch("[0-9a-f]{64}", x["source_sha256"]) and x["lang"] in LANGUAGES,
            "Invalid source",
        )
        _check(simplified(x["text"]) and simplified(x["edition"]), "Unsupported script")
        _check(
            not x.get("derived") and not x.get("review_required"), "Unreviewed source"
        )
        key = x["source_sha256"], a, b
        _check(key not in seen, "Duplicate source interval")
        seen.add(key)
    _check_splits(cases.values(), spans)
    candidates = {cid: set(c["candidate_ids"]) for cid, c in cases.items()}
    seen = set()
    groups = {}
    for j in dataset["judgments"]:
        cid, pid, reviewer = (j[k] for k in ("case_id", "passage_id", "reviewer"))
        _check(
            cid in cases and pid in candidates[cid] and _identifier(reviewer),
            "Invalid review identity",
        )
        _check((cid, pid, reviewer) not in seen, "Duplicate review")
        seen.add((cid, pid, reviewer))
        _check(
            type(j["grade"]) is int
            and j["grade"] in range(4)
            and all(type(j[k]) is bool for k in FIELDS[1:]),
            "Invalid rating",
        )
        _check(not j["unanswerable"] or j["grade"] < 2, "Contradictory rating")
        _check(
            groups.setdefault((cid, reviewer), j["unanswerable"]) == j["unanswerable"],
            "Conflicting case decision",
        )
    for cid, c in cases.items():
        _norm(cid)
        _check(simplified(c["query"]), "Unsupported query")
        _check(
            type(c["approved"]) is bool and c.get("adjudicator") in (None, "owner"),
            "Missing approval",
        )
        if c["approved"]:
            _check(
                resolved(dataset, cid),
                "Approval requires complete independent judgments",
            )
        else:
            _check(
                c["unanswerable"] is None and not c.get("adjudicator"),
                "Unapproved case has a decision",
            )


def _verify_sources(spans, source):
    from .ingest import REGISTRY_SHA256

    _check(
        sha256(_read(source / "philosophy/works.json")).hexdigest() == REGISTRY_SHA256,
        "Source registry changed",
    )

    @lru_cache(maxsize=256)
    def original(work, lang):
        _check(
            re.fullmatch("[a-z0-9_-]+", work) and lang in LANGUAGES, "Bad source key"
        )
        raw = _read(source / "markdown/philosophy" / f"{work}.{lang}.md")
        return raw.decode(), sha256(raw).hexdigest()

    for span in spans:
        text, revision = original(span["work_id"], span["lang"])
        _check(
            revision == span["source_sha256"]
            and text[span["start_offset"] : span["end_offset"]] == span["text"],
            "Source evidence changed",
        )


def _quarantine(root, dataset):
    # New real cohorts must be separated from the entire historical pool,
    # including nonrelevant distractors and overlapping re-chunks.
    incoming = [c for c in dataset["cases"] if c["split"] != "diagnostic"]
    if not incoming or root.resolve() != home_dir() / "annotations":
        return
    ids = {p for case in incoming for p in case["candidate_ids"]}
    for digest, label in ((HISTORICAL, "Historical"), (PILOT, "Pilot")):
        raw = _read(root / digest / "dataset.json")
        _check(sha256(raw).hexdigest() == digest, f"{label} quarantine changed")
        old = json.loads(raw)
        blocked = {r["passage_id"] for r in old["spans"]} | set(old["held_ids"])
        _check(not ids & blocked, f"{label} candidate overlap")
        spans = {x["passage_id"]: x for x in dataset["spans"] + old["spans"]}
        _check_splits(incoming + old["cases"], spans)


def _updated(result):
    validate(result)
    result.pop("version", None)
    result["version"] = _digest(result)
    return result


def shortlist(dataset):
    _check(
        all(x["split"] == "diagnostic" and x.get("shortlist") for x in dataset["cases"])
        and not dataset["judgments"]
        and not dataset.get("coverage"),
        "Expected unjudged full diagnostics",
    )
    cases = [dict(x, candidate_ids=list(x["shortlist"])) for x in dataset["cases"]]
    included = {pid for c in cases for pid in c["candidate_ids"]}
    result = {
        **dataset,
        "cases": cases,
        "parent": dataset["version"],
        "coverage": "shortlist_only",
        "spans": [s for s in dataset["spans"] if s["passage_id"] in included],
    }
    return _updated(result)


def save_version(root, dataset):
    root = Path(root).absolute()
    _check(root.resolve() == root, "Unsafe annotation directory")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check(
        root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o077 == 0,
        "Annotation directory must be private",
    )
    validate(dataset)
    _quarantine(root, dataset)
    body = {k: v for k, v in dataset.items() if k != "version"}
    digest = _digest(body)
    dest = root / digest
    raw = _bytes(body)
    if dest.exists():
        _check(
            _read(dest / "dataset.json") == raw, "Existing annotation version changed"
        )
        return dest
    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp) / "new"
        stage.mkdir(mode=0o700)
        path = stage / "dataset.json"
        with path.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        path.chmod(0o400)
        stage.rename(dest)
    return dest


def load_version(path: Path):
    path = Path(path)
    if path.name != "dataset.json":
        path = path / "dataset.json"
    raw = _read(path)
    _check(sha256(raw).hexdigest() == path.parent.name, "Version digest mismatch")
    data = json.loads(raw)
    _check(_bytes(data) == raw and "version" not in data, "Invalid annotation encoding")
    validate(data)
    _quarantine(path.parent.parent, data)
    if data.get("verified_registry"):
        _verify_sources(data["spans"], SOURCE)
    data["version"] = path.parent.name
    return data


def _source_rows(home, wanted):
    with database(home / "index/study_partner") as db:
        result = db.execute(
            "SELECT passage_id,work_id,lang,chapter_id,edition,source_sha256,start_offset,end_offset,text FROM passages"
        )
        fields = [d[0] for d in result.description]
        found = {
            v[0]: dict(zip(fields, v)) for v in result.fetchall() if v[0] in wanted
        }
    _check(set(found) == wanted, "Pool references an unknown passage")
    _verify_sources(found.values(), SOURCE)
    return found


def prepare(home, trial):
    raw = _read(trial / "report.json")
    _check(sha256(raw).hexdigest() == REPORT, "Unreviewed recall trial")
    report = json.loads(raw)
    groups = {}
    for scope, expected in FROZEN.items():
        data = _read(trial / scope / "candidates.json")
        _check(
            sha256(data).hexdigest() == report[scope]["sha256"],
            "Changed candidate file",
        )
        frozen = _read(
            home / "benchmark" / scope.removeprefix("main").lstrip("/") / "pools.json"
        )
        _check(sha256(frozen).hexdigest() == expected, "Changed historical questions")
        for source, variants in zip(json.loads(frozen), json.loads(data), strict=True):
            # Only use question text and the actual request filter. Never consult labels.
            language = {
                "zh": "zh-Hans",
                "vi": "vi",
                "en": "en",
                "vi_to_hans": "zh-Hans",
                "hans_to_vi": "vi",
                "cross": None,
            }[source["group"]]
            key = source["query"], language
            full, priority = groups.setdefault(key, (set(), set()))
            for ids in variants.values():
                full.update(ids)
                priority.update(ids[:3])
    _check(len(groups) == 38, "Unexpected diagnostic size")
    refs = _source_rows(home, set().union(*(g[0] for g in groups.values())))
    eligible = {
        pid
        for pid, r in refs.items()
        if simplified(r["text"]) and simplified(r["edition"])
    }
    cases = []
    for (query, lang), (pool, priority) in groups.items():
        cid = "diag-" + _digest([query, lang])[:24]
        ids = sorted(pool & eligible, key=lambda p: _digest([cid, p]))
        cases.append(
            dict(
                id=cid,
                query=query,
                language_filter=lang,
                split="diagnostic",
                family="legacy",
                concept="legacy",
                legacy=True,
                candidate_ids=ids,
                shortlist=[p for p in ids if p in priority],
                approved=False,
                adjudicator=None,
                unanswerable=None,
            )
        )
    dataset = dict(
        schema=1,
        verified_registry=True,
        cases=sorted(cases, key=lambda c: c["id"]),
        spans=[refs[i] for i in sorted(eligible)],
        judgments=[],
        held_ids=sorted(set(refs) - eligible),
    )
    return save_version(home / "annotations", dataset)


def preview(dataset, case_id, reviewer="owner", limit=5, offset=0):
    _check(
        _identifier(reviewer) and 1 <= limit <= 20 and offset >= 0,
        "Invalid preview options",
    )
    case = next(c for c in dataset["cases"] if c["id"] == case_id)
    done = {
        j["passage_id"]
        for j in dataset["judgments"]
        if j["reviewer"] == reviewer and j["case_id"] == case_id
    }
    spans = {s["passage_id"]: s for s in dataset["spans"]}
    priority = set(case.get("shortlist", []))
    ids = [p for p in case["candidate_ids"] if p not in done]
    ids.sort(key=lambda p: (p not in priority, _digest([case_id, reviewer, p])))
    return dict(
        case_id=case_id,
        query=case["query"],
        language_filter=case["language_filter"],
        remaining=len(ids),
        candidates=[spans[p] for p in ids[offset : offset + limit]],
    )


def submit(dataset, reviewer, ratings):
    _check(_identifier(reviewer) and ratings, "Missing reviewer or ratings")
    open_cases = {c["id"] for c in dataset["cases"] if not c["approved"]}
    for row in ratings:
        _check(
            set(row) == {"case_id", "passage_id", *FIELDS}
            and row["case_id"] in open_cases,
            "Unexpected rating fields or closed case",
        )
    result = {
        **dataset,
        "parent": dataset["version"],
        "judgments": dataset["judgments"]
        + [dict(r, reviewer=reviewer) for r in ratings],
    }
    return _updated(result)


def approve(dataset, case_id, unanswerable, adjudicate=False):
    _check(type(unanswerable) is bool, "Explicit answerability required")
    case = next(c for c in dataset["cases"] if c["id"] == case_id)
    _check(not case["approved"], "Case already approved")
    changed = dict(
        case,
        approved=True,
        unanswerable=unanswerable,
        adjudicator="owner" if adjudicate else None,
    )
    result = {
        **dataset,
        "parent": dataset["version"],
        "cases": [changed if c is case else c for c in dataset["cases"]],
    }
    return _updated(result)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("prepare")
    p.add_argument("--trial", type=Path, required=True)
    for cmd in ("preview", "submit", "approve", "shortlist"):
        p = commands.add_parser(cmd)
        p.add_argument("version", type=Path)
        if cmd in ("preview", "submit"):
            p.add_argument("--reviewer", default="owner")
        if cmd == "preview":
            p.add_argument("--case")
            p.add_argument("--limit", type=int, default=5)
            p.add_argument("--offset", type=int, default=0)
        if cmd == "submit":
            p.add_argument("ratings", type=Path)
        if cmd == "approve":
            p.add_argument("--case", required=True)
            p.add_argument(
                "--decision", choices=["answerable", "unanswerable"], required=True
            )
            p.add_argument("--adjudicate", action="store_true")
    args = parser.parse_args()
    if args.action == "prepare":
        print(prepare(home_dir(), args.trial))
        return
    data = load_version(args.version)
    if args.action == "preview":
        print(
            json.dumps(
                preview(
                    data,
                    args.case or data["cases"][0]["id"],
                    args.reviewer,
                    args.limit,
                    args.offset,
                ),
                ensure_ascii=False,
            )
        )
        return
    if args.action == "shortlist":
        result = shortlist(data)
    elif args.action == "submit":
        result = submit(
            data,
            args.reviewer,
            [json.loads(line) for line in _read(args.ratings).splitlines()],
        )
    else:
        result = approve(
            data, args.case, args.decision == "unanswerable", args.adjudicate
        )
    print(
        save_version(
            args.version.parent
            if args.version.name != "dataset.json"
            else args.version.parent.parent,
            result,
        )
    )


if __name__ == "__main__":
    main()
