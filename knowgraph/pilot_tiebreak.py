"""Offline third-pass packet and strict advisory-grade import for the pinned pilot."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile

from . import annotations as ann, pilot_judge as judge
from .ingest import REGISTRY_SHA256
from .pilot_cases import offline
from .pilot_review import _votes

ALIASES = ("qwen4", "nemo")
# Reject contact details and local or remote locators instead of editing quotations.
PRIVATE = re.compile(
    r"(?i)(?:[\w.+-]+@[\w.-]+|(?:https?|file)://|www\.|(?:^|\s)(?:/|~/|\.\./)|"
    r"[a-z]:\\|\\\\|(?:\d[ .()-]?){9,}|[\x00-\x08\x0b\x0c\x0e-\x1f])"
)


def require(ok):
    if not ok:
        raise ValueError("Tiebreak integrity or eligibility check failed")


def eligible(home):
    """Trust only signed-off registry membership and the exact synthetic snapshot."""
    require(ann._read(home / "pilot/version.txt") == (ann.PILOT + "\n").encode())
    dataset = ann.load_version(home / "annotations" / ann.PILOT)
    require(
        dataset["version"] == ann.PILOT
        and dataset["synthetic"] is True
        and dataset["verified_registry"] is True
        and not dataset["judgments"]
    )
    reports = [judge.load_result(home, ann.PILOT, a) for a in ALIASES]
    require(len({r["model"] for r in reports}) == 2)
    # load_result revalidates every excerpt, source hash, locator and packet.
    votes = [
        _votes(dataset, result, alias)[0]
        for result, alias in zip(reports, ALIASES, strict=True)
    ]
    raw = ann._read(ann.SOURCE / "philosophy/works.json")
    require(sha256(raw).hexdigest() == REGISTRY_SHA256)
    registry = {
        (w["work_id"], lang): meta
        for w in json.loads(raw)["works"]
        for lang, meta in w["languages"].items()
    }
    pairs, counts = select(dataset, votes, registry)
    return pairs, counts, [ann._digest(r) for r in reports]


def select(dataset, votes, registry):
    spans = {s["passage_id"]: s for s in dataset["spans"]}
    pairs = {}
    counts = Counter(total=0, missing=0, agreement=0, ordinal_only=0, crossing=0)
    for case in dataset["cases"]:
        require(
            case["synthetic"] is True
            and case["split"] == "diagnostic"
            and case["approved"] is False
        )
        for pid in case["candidate_ids"]:
            pair = (case["id"], pid)
            counts["total"] += 1
            if any(pair not in v for v in votes):
                counts["missing"] += 1
                continue
            grades = [v[pair]["grade"] for v in votes]
            require(
                len(grades) == 2 and all(type(g) is int and 0 <= g <= 3 for g in grades)
            )
            if grades[0] == grades[1]:
                counts["agreement"] += 1
                continue
            if not min(grades) < 2 <= max(grades):
                counts["ordinal_only"] += 1
                continue
            s = spans[pid]
            lang = s["lang"]
            work = s["work_id"]
            meta = registry[work, lang]
            require(
                lang in ann.LANGUAGES
                and lang == case["language_filter"]
                and re.fullmatch("[a-z0-9_-]+", work)
                and meta["status"] == "included"
                and not meta.get("derived")
                and meta["edition"] == s["edition"]
                and not s.get("derived")
                and not s.get("review_required")
            )
            # Some public edition fields contain a zip filename after the edition name.
            edition = s["edition"].split(" / ", 1)[0]
            require(re.fullmatch(r"[\w ()-]+", edition))
            item = dict(
                query=case["query"],
                lang=lang,
                work=work,
                edition=edition,
                text=s["text"],
            )
            require(
                all(
                    isinstance(v, str) and v.strip() and not PRIVATE.search(v)
                    for v in item.values()
                )
            )
            require(pair not in pairs)
            pairs[pair] = (item, grades)
            counts["crossing"] += 1
    return pairs, dict(counts)


def packet(pairs, mapping):
    require(type(mapping) is dict and len(mapping) == len(pairs))
    require(
        all(
            re.fullmatch("[0-9a-f]{16}", k) and type(p) is list and len(p) == 2
            for k, p in mapping.items()
        )
    )
    require({tuple(p) for p in mapping.values()} == pairs.keys())
    return [dict(key=k, **pairs[tuple(mapping[k])][0]) for k in sorted(mapping)]


def prepare(home):
    pilot = home / "pilot"
    require(pilot.is_dir())
    judge._private(pilot)
    pairs, counts, reports = eligible(home)
    root = pilot / "tiebreak"
    if not root.exists():
        require(not root.is_symlink())
        mapping = {secrets.token_hex(8): list(pair) for pair in pairs}
        blind = packet(pairs, mapping)
        with tempfile.TemporaryDirectory(dir=pilot) as tmp:
            stage = Path(tmp) / "tiebreak"
            stage.mkdir(mode=0o700)
            judge._write(
                stage / "private.json",
                dict(
                    version=ann.PILOT,
                    reports=reports,
                    mapping=mapping,
                    blind_sha256=ann._digest(blind),
                ),
            )
            path = stage / "blind.json"
            path.write_bytes(ann._bytes(blind))
            path.chmod(0o400)
            stage.rename(root)
    judge._private(root)
    record = judge._read(root / "private.json")
    require(record["version"] == ann.PILOT and record["reports"] == reports)
    mapping = record["mapping"]
    blind = packet(pairs, mapping)
    require(record["blind_sha256"] == ann._digest(blind))
    require(ann._read(root / "blind.json") == ann._bytes(blind))
    for path in (root / "private.json", root / "blind.json"):
        require(
            path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o777 == 0o400
        )
    summary = dict(
        **counts,
        questions=len({k[0] for k in pairs}),
        blind_sha256=ann._digest(blind),
        size_bytes=len(ann._bytes(blind)),
    )
    return summary, mapping, pairs


def resolve(mapping, pairs, answers):
    require(type(answers) is dict and mapping.keys() == answers.keys())
    rows = []
    counts = Counter(
        relevant=0, nonrelevant=0, resolved_ordinal=0, unresolved_ordinal=0
    )
    for k, p in sorted(mapping.items()):
        g = answers[k]
        require(type(g) is int and 0 <= g <= 3)
        votes = [*pairs[tuple(p)][1], g]
        relevant = sum(x >= 2 for x in votes) >= 2
        majority = next((x for x in votes if votes.count(x) >= 2), None)
        counts["relevant" if relevant else "nonrelevant"] += 1
        counts["unresolved_ordinal" if majority is None else "resolved_ordinal"] += 1
        rows.append(dict(key=k, grade=g, relevant=relevant, ordinal=majority))
    return dict(counts), rows


def ingest(home, path):
    summary, mapping, pairs = prepare(home)
    path = path.expanduser().absolute()
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 65536)
    answers = json.loads(ann._read(path), object_pairs_hook=judge._unique)
    counts, rows = resolve(mapping, pairs, answers)
    result = dict(
        version=ann.PILOT, advisory=True, summary={**summary, **counts}, rows=rows
    )
    destination = home / "pilot/tiebreak/majority.json"
    if not destination.exists():
        judge._write(destination, result)
    require(judge._read(destination) == result)
    return result["summary"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("prepare")
    commands.add_parser("ingest").add_argument("answers", type=Path)
    args = parser.parse_args()
    sys.addaudithook(offline)
    os.umask(0o077)
    try:
        home = ann.home_dir()
        result = (
            prepare(home)[0] if args.cmd == "prepare" else ingest(home, args.answers)
        )
    except Exception:
        raise SystemExit(
            "No verified tiebreak result. Check inputs and private snapshots."
        ) from None
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
