"""Offline three-lane vote audit. Never turns votes into alignment labels."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import combinations
import math
import os
from pathlib import Path
import random
import re
import tempfile

from . import (
    calibration_audit_packet as scope,
    annotations as ann,
    pilot_judge as local,
)
from .goose import local_only, MODEL
from .parallel_audit import require
from .partner import home_dir

BLIND = "cf45f6971503abe4cb7df3c9a778369c9d591dcdd61664a59a489a53885643e1"
PRIVATE = "a61138f27918ce066934651dba7c9b4bb22a9be0d0e0cf33d00270c51da6e1cf"
LANES = ("qwen", "bppc", "sonnet")
LABELS = {"F": "full", "P": "partial", "D": "different"}
CODES = tuple(LABELS) + ("U",)
MCP = {"bppc": "paired/m62-bppc.json", "sonnet": "sonnet/m62-sonnet.json"}


def frozen(folder):
    raw = scope.read(folder / "blind.json")
    key = scope.read(folder / "private.json")
    require(
        scope.digest(raw) == BLIND
        and scope.digest(key) == PRIVATE
        and scope.digest(scope.read(folder / "rubric.txt")) == scope.RUBRIC,
        "Unexpected inputs",
    )
    return scope.blinded(raw), scope.load(key)["items"]


def lock(path, data):
    require(
        path.parent.resolve() == path.parent and not path.parent.stat().st_mode & 0o077,
        "Private folder required",
    )
    if path.exists():
        require(scope.read(path) == data, "Immutable evidence mismatch")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent) as f:
        f.write(data)
        f.flush()
        os.fchmod(f.fileno(), 0o400)
        os.fsync(f.fileno())
        os.link(f.name, path)


def attest(home):
    root = home / "calibration"
    blind, key = frozen(root)
    evidence = scope.packet(home)
    flags = {
        k: scope.risks(v["a"], v["b"])
        for k, v in blind.items()
        if not key[k]["control"]
    }
    private = root / "audit"
    local._private(private)
    lock(private / "inputs.json", ann._bytes(dict(**evidence, flags=flags)))
    return evidence


def votes(raw, ids):
    data = scope.load(raw)
    require(
        type(data) is dict and len(data) == 42 and data.keys() == set(ids),
        "Wrong vote coverage",
    )
    require(
        all(type(v) is str and v in CODES for v in data.values()),
        "Unexpected vote code",
    )
    return data


def import_verified(home, lane, run, provider, model, expected):
    """Owner-coordinated import only, after separate MCP verification of provider and bytes."""
    require(
        lane in MCP
        and re.fullmatch("run-[0-9a-f]{12}", run)
        and all(
            re.fullmatch("[A-Za-z0-9:/+_.@-]{1,140}", s) for s in (model, provider)
        ),
        "Missing run provenance",
    )
    folder = home / "calibration"
    blind, _ = frozen(folder)
    raw = scope.read(
        Path(__file__).resolve().parents[2] / "knowgraph-wt" / MCP[lane], private=False
    )
    require(scope.digest(raw) == expected, "Unverified output digest")
    votes(raw, blind)
    provenance = dict(
        version=1,
        lane=lane,
        provider=provider,
        model=model,
        run_id=run,
        answers_sha256=expected,
        blind_sha256=BLIND,
        rubric_sha256=scope.RUBRIC,
    )
    lock(folder / "audit" / (lane + "-run.json"), ann._bytes(provenance))
    lock(folder / (lane + ".json"), raw)
    return expected


def qwen_provenance(folder, answers, blind):
    raw = scope.read(folder / "qwen-run.json")
    d = scope.load(raw)
    expected = dict(
        provider="oMLX",
        model=MODEL,
        endpoint="http://127.0.0.1:8000",
        fallback="none",
        batch_size=6,
        blind_sha256=BLIND,
        rubric_sha256=scope.RUBRIC,
        answers_sha256=ann._digest(answers),
        format="strict_json_schema",
    )
    require(expected.items() <= d.items() and len(d["batches"]) == 7, "Wrong local run")
    rubric = scope.read(folder / "rubric.txt").decode()
    for i, batch in enumerate(d["batches"]):
        rows = list(blind.values())[i * 6 : i * 6 + 6]
        keys = [r["id"] for r in rows]
        definition = dict(
            type="object",
            properties={k: dict(type="string", enum=list(CODES)) for k in keys},
            required=keys,
            additionalProperties=False,
        )
        request = dict(
            model=MODEL,
            messages=[
                dict(role="system", content=rubric),
                dict(role="user", content=ann._bytes(rows).decode()),
            ],
            response_format=dict(
                type="json_schema",
                json_schema=dict(
                    name="parallel_sentence", strict=True, schema=definition
                ),
            ),
        )
        digest = ann._digest(request)
        require(
            batch["request_sha256"] == digest
            and batch["model"] == MODEL
            and re.fullmatch("[a-f0-9]{64}", batch["response_sha256"]),
            "Changed local batch",
        )
        record = scope.load(scope.read(folder / "qwen-batches" / (digest + ".json")))
        stamp = record.pop("sha256")
        require(
            stamp == ann._digest(record)
            and record
            == dict(
                **batch, state=d["conditions"], answers={k: answers[k] for k in keys}
            ),
            "Batch provenance",
        )
    return scope.digest(raw)


def remote_provenance(folder, lane, digest):
    raw = scope.read(folder / "audit" / (lane + "-run.json"))
    report = scope.load(raw)
    require(
        report["lane"] == lane
        and report["version"] == 1
        and report["answers_sha256"] == digest
        and report["blind_sha256"] == BLIND
        and report["rubric_sha256"] == scope.RUBRIC
        and re.fullmatch("run-[0-9a-f]{12}", report["run_id"])
        and report["provider"]
        and report["model"],
        "Wrong external provenance",
    )
    return scope.digest(raw)


def wilson(hits, n):
    require(0 <= hits <= n, "Invalid count")
    result = dict(count=hits, n=n, rate=None, interval=None)
    if n:
        z = 1.959963984540054
        p = hits / n
        center = (hits + z * z / 2) / (n + z * z)
        radius = z * math.sqrt(hits * (1 - p) + z * z / 4) / (n + z * z)
        result.update(
            rate=p,
            interval=[
                0.0 if not hits else center - radius,
                1.0 if hits == n else center + radius,
            ],
        )
    return result


def kappa(rows):
    n = len(rows)
    a = Counter(x for x, y in rows)
    b = Counter(y for x, y in rows)
    expected = sum(a[k] * b[k] for k in CODES)
    if n * n == expected:
        return None
    return (n * sum(x == y for x, y in rows) - expected) / (n * n - expected)


def agreement(rows, bootstrap=False):
    k = kappa(rows)
    result = dict(wilson(sum(x == y for x, y in rows), len(rows)), kappa=k)
    if bootstrap:
        randomizer = random.Random(20261222)
        good = sorted(
            sample
            for _ in range(2000)
            if (sample := kappa(randomizer.choices(rows, k=len(rows)))) is not None
        )
        result["kappa_draws"] = len(good)
        result["kappa_interval"] = (
            [
                good[math.floor(0.025 * (len(good) - 1))],
                good[math.ceil(0.975 * (len(good) - 1))],
            ]
            if good
            else None
        )
    return result


def analyze(items, lanes, bootstrap=False):
    pairs = {}
    for x, y in combinations(lanes, 2):
        rows = [(i["votes"][x], i["votes"][y]) for i in items]
        pairs[x + "-" + y] = dict(
            all=agreement(rows, bootstrap),
            definite=agreement([r for r in rows if "U" not in r], bootstrap),
        )
    triple = None
    if len(lanes) == 3:
        same = Counter()
        for item in items:
            codes = set(item["votes"].values())
            if len(codes) == 1:
                same[next(iter(codes))] += 1
        triple = dict(
            agreement=wilson(same.total(), len(items)),
            substantive=wilson(same.total() - same["U"], len(items)),
            by_code=dict(same),
        )
    return dict(n=len(items), pairwise=pairs, three_way=triple)


def summarize(items, lanes):
    columns = {}
    for field in ("languages", "relation", "stratum"):
        groups = defaultdict(list)
        for item in items.values():
            groups[item[field]].append(item)
        columns[field] = {k: analyze(v, lanes) for k, v in groups.items()}
    return dict(
        lanes=list(lanes), overall=analyze(list(items.values()), lanes, True), **columns
    )


def verdict(row, eligible):
    if not eligible:
        return "held", "lane_failed"
    codes = set(row.values())
    if "U" in codes:
        return "held", "uncertain"
    if len(codes) != 1:
        return "held", "disagreement"
    return LABELS[next(iter(codes))], "unanimous"


def aggregate(key, answers, origins, flags):
    lanes = {}
    controls = {k: v["control"] for k, v in key.items() if v["control"] is not None}
    require(Counter(controls.values()) == dict(F=2, D=2, P=2), "Invalid controls")
    for lane in LANES:
        values = answers.get(lane)
        valid = values is not None
        if valid:
            require(
                values.keys() == key.keys()
                and all(x in CODES for x in values.values()),
                "Invalid responses",
            )
        correct = (
            sum(values[k] == code for k, code in controls.items()) if valid else None
        )
        lanes[lane] = dict(
            **origins[lane],
            valid=valid,
            controls_correct=correct,
            eligible=correct == 6,
        )
    raw = [lane for lane in LANES if lanes[lane]["valid"]]
    eligible = [lane for lane in LANES if lanes[lane]["eligible"]]
    items = {}
    for k, r in sorted(key.items()):
        if k in controls:
            continue
        row = {lane: answers[lane][k] if lane in raw else None for lane in LANES}
        status, reason = verdict(row, len(eligible) == 3)
        items[k] = dict(
            votes=row,
            status=status,
            reason=reason,
            control=False,
            languages=r["a"]["lang"] + "-" + r["b"]["lang"],
            relation=r["relation"],
            stratum=r["stratum"],
            flags=flags[k],
        )
    require(len(items) == 36, "Wrong evidence denominator")
    summary = dict(
        raw=summarize(items, raw),
        qualified=summarize(items, eligible),
        decisions=dict(Counter(item["status"] for item in items.values())),
        reasons=dict(Counter(item["reason"] for item in items.values())),
    )
    return dict(
        version=1,
        blind_sha256=BLIND,
        rubric_sha256=scope.RUBRIC,
        private_sha256=PRIVATE,
        lanes=lanes,
        items=items,
        summary=summary,
    )


ATTESTATION = "41fb01dc708b9064b4ea6046f5ac3eb227c99e0eeb6e61b294d48654aa47060f"


def triage(items):
    """Select all held examples and one blinded agreement per available language pair."""
    groups = defaultdict(list)
    held = []
    categories = Counter()
    flags = Counter()
    patterns = Counter()
    identity = ann._digest([BLIND, scope.SNAPSHOT, scope.QUARANTINE, scope.RUBRIC])
    for key, row in items.items():
        if row["status"] == "held":
            held.append(key)
            categories[row["languages"]] += 1
            flags.update(row["flags"])
            decision = set(row["votes"].values())
            patterns["/".join(sorted(d or "missing" for d in decision))] += 1
        else:
            alias = ann._digest([identity, "human", key])[:16]
            groups[row["languages"]].append((ann._digest(["spot", alias]), key))
    checks = [min(group)[1] for group in groups.values()]
    return dict(
        held=sorted(held),
        disputed_languages=dict(categories),
        patterns=dict(patterns),
        held_flags=dict(flags),
        blind_spots=sorted(checks),
        spot_flags=dict(Counter(f for k in checks for f in items[k]["flags"])),
    )


def recompute(home):
    folder = home / "calibration"
    blind, key = frozen(folder)
    raw = scope.read(folder / "audit/inputs.json")
    require(scope.digest(raw) == ATTESTATION, "Stale attestation")
    require(
        scope.audit.file_digest(home / "sentences/alignment.sqlite") == scope.SNAPSHOT
        and scope.audit.file_digest(home / "sentences/audit/quarantine.json")
        == scope.QUARANTINE,
        "Changed release",
    )
    evidence = scope.load(raw)
    flags = {
        k: scope.risks(v["a"], v["b"])
        for k, v in blind.items()
        if not key[k]["control"]
    }
    require(flags == evidence["flags"], "Changed blind risk checks")
    answers = {}
    origins = {}
    for lane in LANES:
        digest = trace = None
        try:
            raw = scope.read(folder / (lane + ".json"))
            digest = scope.digest(raw)
            data = votes(raw, blind)
            trace = (
                qwen_provenance(folder, data, blind)
                if lane == "qwen"
                else remote_provenance(folder, lane, digest)
            )
            answers[lane] = data
        except (ValueError, OSError, TypeError, KeyError, RecursionError):
            pass
        origins[lane] = dict(sha256=digest, provenance_sha256=trace)
    obj = aggregate(key, answers, origins, flags)
    obj["summary"]["triage"] = triage(obj["items"])
    return obj


def verify_report(home):
    root = home / "calibration/audit"
    report = recompute(home)
    require(
        scope.read(root / "report.json") == ann._bytes(report),
        "Unverified calibration report",
    )
    return report


def publish(home):
    report = recompute(home)
    lock(home / "calibration/audit/report.json", ann._bytes(report))
    return verify_report(home)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["attest", "inspect", "publish", "verify"])
    args = parser.parse_args()
    local_only()
    os.umask(0o077)
    home = home_dir()
    if args.action == "attest":
        print(attest(home))
        return
    report = {"inspect": recompute, "publish": publish, "verify": verify_report}[
        args.action
    ](home)
    stats = report["summary"]
    print(
        dict(
            sha256=ann._digest(report),
            lanes={k: r["controls_correct"] for k, r in report["lanes"].items()},
            decisions=stats["decisions"],
            raw=stats["raw"]["overall"],
            qualified=stats["qualified"]["overall"],
            reasons=stats["reasons"],
        )
    )


if __name__ == "__main__":
    main()
