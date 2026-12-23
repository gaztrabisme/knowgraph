"""Offline retrieval evaluation. Keep designated IDs and judged spans separate."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
import math
import os
from pathlib import Path
import sys
from tempfile import mkdtemp

ARMS = {"rrf_40": 40, "balanced_80": 80, "balanced_200": 200}
CUTS = (3, 40, 80, 200)
SOURCE = ("source_sha256", "edition", "work_id", "lang")


def summarize(scores, families, *, expected=()):
    """Pair only the eligible cases common to both arms at each cutoff."""
    from .paired import paired_delta

    means = {}
    pairs = {}
    keys = sorted(
        set(expected)
        | {k for arm in scores.values() for row in arm.values() for k in row}
    )
    for metric in keys:
        eligible = {}
        for arm, rows in scores.items():
            values = {
                k: float(v[metric])
                for k, v in rows.items()
                if v.get(metric) is not None
            }
            eligible[arm] = values
            means.setdefault(arm, {})[metric] = {
                "mean": math.fsum(values.values()) / len(values) if values else None,
                "cases": len(values),
                "withheld": len(families) - len(values),
            }
        for old, new in combinations(scores, 2):
            shared = sorted(eligible[old].keys() & eligible[new].keys())
            delta = None
            if shared:
                before, after = (
                    {k: eligible[arm][k] for k in shared} for arm in (old, new)
                )
                delta = paired_delta(
                    before, after, {k: families[k] for k in shared}, seed=42, draws=2000
                )
            pairs.setdefault(f"{new}_minus_{old}", {})[metric] = delta
    return {
        "means": means,
        "paired": pairs,
        "cases": len(families),
        "families": len(set(families.values())),
    }


def diagnostic(trial, benchmark):
    """Legacy development proxies only. No relevance judgments are inferred."""
    from .recall import FROZEN, load_ids

    report = {}
    for scope, finger in FROZEN.items():
        raw = (
            benchmark / scope.removeprefix("main").lstrip("/") / "pools.json"
        ).read_bytes()
        if sha256(raw).hexdigest() != finger:
            raise ValueError("Historical inputs changed")
        refs = json.loads(raw)
        groups = {str(i): r["gold"] for i, r in enumerate(refs)}
        scores = {}
        for arm, n in ARMS.items():
            lists = load_ids(trial, scope, arm.rsplit("_", 1)[0], n)
            rows = {}
            for i, (r, ids) in enumerate(zip(refs, lists, strict=True)):
                if n == 40 and ids != r["ids"]:
                    raise ValueError("Baseline drift")
                gold = r["gold"]
                rows[str(i)] = {
                    f"hit@{k}": int(gold in ids[:k]) if k <= n else None for k in CUTS
                }
                rows[str(i)]["pool_hit"] = int(gold in ids)
                rows[str(i)]["rr@10"] = (
                    1 / (ids.index(gold) + 1) if gold in ids[:10] else 0
                )
            scores[arm] = rows
        report[scope] = summarize(scores, groups)
    return report


def _source(row):
    key = tuple(row.get(k) for k in SOURCE)
    start, end, text = row.get("start_offset"), row.get("end_offset"), row.get("text")
    if (
        not all(isinstance(x, str) and x for x in key)
        or len(key[0]) != 64
        or any(x not in "0123456789abcdef" for x in key[0])
        or type(start) is not int
        or type(end) is not int
        or not isinstance(text, str)
        or not 0 <= start < end
        or end - start != len(text)
    ):
        raise ValueError("Invalid source interval")
    return key, start, end, text


def _units(anchors):
    """Conservatively collapse overlapping evidence within one source revision."""
    grouped = defaultdict(list)
    for span, grade in anchors:
        key, a, b, text = _source(span)
        if type(grade) is not int or grade not in range(4):
            raise ValueError("Invalid grade")
        grouped[key].append((a, b, text, grade))
    units = []
    for key, spans in grouped.items():
        last = -1
        for a, b, text, g in sorted(spans):
            if a >= last:
                units.append((key, g, []))
            elif g != units[-1][1]:
                return None
            units[-1][2].append((a, b, text))
            last = max(b, last)
    return units


def score_spans(anchors, ranking, depth):
    """A full verbatim reference may be reconstructed across multiple ranked slices."""
    if depth not in ARMS.values() or len(ranking) > depth:
        raise ValueError("Invalid returned depth")
    units = _units(anchors)
    if units is None:
        return None
    grades = [u[1] for u in units if u[1] > 0]
    positives = sum(g >= 2 for g in grades)
    if not positives:
        return None
    # None inside the list marks a held or unjudged rank. Never compact the prefix.
    documents = [_source(r) if r is not None else (None, 0, 0, "") for r in ranking]
    # Each matching fragment stays unresolved until a complete reference is covered.
    gains = [0] * len(documents)
    known_at = [math.inf] * len(documents)
    recovered = []
    for key, grade, alternates in units:
        first = math.inf
        for a, b, text in alternates:
            fragments = []
            completed = math.inf
            for rank, (doc, x, y, body) in enumerate(documents, 1):
                left, right = max(a, x), min(b, y)
                if key != doc or left >= right:
                    continue
                if text[left - a : right - a] != body[left - x : right - x]:
                    raise ValueError("Source text mismatch")
                fragments.append((left, right, rank))
                if math.isinf(completed):
                    cursor = a
                    for start, stop, _ in sorted(fragments):
                        if start > cursor:
                            break
                        cursor = max(cursor, stop)
                    if cursor == b:
                        completed = rank
            for _, _, rank in fragments:
                known_at[rank - 1] = min(known_at[rank - 1], max(rank, completed))
            first = min(first, completed)
        if grade > 0 and math.isfinite(first):
            if grade >= 2:
                recovered.append(first)
            # One rank has one gain even when a long result covers multiple references.
            gains[first - 1] = max(gains[first - 1], grade)

    def unknown(k):
        return sum(t > k for t in known_at[:k])

    def dcg(items):
        return math.fsum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(items[:5]))

    scores = {
        f"pooled_recall@{k}": sum(rank <= k for rank in recovered) / positives
        if k <= depth and not unknown(k)
        else None
        for k in CUTS
    }
    scores["ndcg@5"] = (
        None if unknown(5) else dcg(gains) / dcg(sorted(grades, reverse=True))
    )
    scores["mrr@10"] = (
        None
        if unknown(10)
        else next((1 / i for i, g in enumerate(gains[:10], 1) if g >= 2), 0)
    )
    return scores, {str(k): unknown(k) for k in (*CUTS, 5, 10) if k <= depth}


def judged(dataset, submissions, *, subset=None):
    """Evaluate one explicitly named split. Never promote missing judgments to negatives."""
    from .annotations import validate, resolved

    validate(dataset)
    split = submissions["split"]
    arms = submissions["arms"]
    if (
        submissions["version"] != dataset["version"]
        or split not in {"train", "dev", "test", "diagnostic"}
        or not arms
        or not set(arms) <= ARMS.keys()
    ):
        raise ValueError("Version, split or arm mismatch")
    cases = {r["id"]: r for r in dataset["cases"] if r["split"] == split}
    if subset is not None:
        cases = {k: c for k, c in cases.items() if k in subset}
    if not cases or any(not set(rows) <= cases.keys() for rows in arms.values()):
        raise ValueError("Unknown or out-of-split case")
    flags = submissions.get("abstained", {})
    if not set(flags) <= set(arms) or any(
        not set(rows) <= cases.keys()
        or any(v is not None and type(v) is not bool for v in rows.values())
        for rows in flags.values()
    ):
        raise ValueError("Invalid abstention data")
    spans = {s["passage_id"]: s for s in dataset["spans"]}
    families = {i: c["family"] for i, c in cases.items()}
    scores = {arm: {} for arm in ARMS if arm in arms}
    held = Counter()
    missing = Counter()
    unknown = {arm: Counter() for arm in scores}
    for i, c in cases.items():
        labels = resolved(dataset, i) if c["approved"] else {}
        if (
            not labels
            or set(labels) != set(c["candidate_ids"])
            or c["unanswerable"] is None
        ):
            held["unresolved"] += 1
            continue
        if c["unanswerable"]:
            held["unanswerable"] += 1
            for arm in scores:
                scores[arm][i] = {"abstention_correct": flags.get(arm, {}).get(i)}
            continue
        anchors = [(spans[pid], r["grade"]) for pid, r in labels.items()]
        if _units(anchors) is None or not any(g >= 2 for _, g in anchors):
            held["conflicting_overlap_or_no_positive"] += 1
            continue
        for arm in scores:
            if arms[arm].get(i) is None:
                missing[arm] += 1
                continue
            ranking = arms[arm][i]
            if not isinstance(ranking, list):
                raise ValueError("Expected ordered source spans")
            language = c.get("language_filter")
            if language == "zh":
                language = "zh-Hans"
            if language and any(
                r is not None and r.get("lang") != language for r in ranking
            ):
                raise ValueError("Result outside requested language")
            scores[arm][i], counts = score_spans(anchors, ranking, ARMS[arm])
            unknown[arm].update(counts)
    return {
        **summarize(
            scores,
            families,
            expected=[
                "ndcg@5",
                "mrr@10",
                "abstention_correct",
                *(f"pooled_recall@{k}" for k in CUTS),
            ],
        ),
        "split": split,
        "coverage": dataset.get("coverage", "judged_pool"),
        "withheld_cases": held,
        "missing_rankings": missing,
        "unjudged_results_by_cutoff": unknown,
    }


def replay(dataset, trial, benchmark):
    """Use frozen order, retaining unknown ranks even for a shortlist-only review."""
    from .annotations import REPORT, validate
    from .recall import FROZEN, load_ids

    validate(dataset)
    if sha256((trial / "report.json").read_bytes()).hexdigest() != REPORT:
        raise ValueError("Unrecognized recall snapshot")
    cases = {
        (r["query"], r["language_filter"]): r
        for r in dataset["cases"]
        if r["split"] == "diagnostic" and r.get("legacy")
    }
    if len(cases) != 38:
        raise ValueError("Requires the full historical diagnostic case list")
    spans = {s["passage_id"]: s for s in dataset["spans"]}
    reports = {}
    for scope, fingerprint in FROZEN.items():
        raw = (
            benchmark / scope.removeprefix("main").lstrip("/") / "pools.json"
        ).read_bytes()
        if sha256(raw).hexdigest() != fingerprint:
            raise ValueError("Historical inputs changed")
        refs = json.loads(raw)
        arms = {}
        for arm, n in ARMS.items():
            lists = load_ids(trial, scope, arm.rsplit("_", 1)[0], n)
            mapping = {}
            for ref, ids in zip(refs, lists, strict=True):
                lang = {
                    "zh": "zh-Hans",
                    "vi": "vi",
                    "en": "en",
                    "vi_to_hans": "zh-Hans",
                    "hans_to_vi": "vi",
                    "cross": None,
                }[ref["group"]]
                case = cases[(ref["query"], lang)]
                eligible = set(case["candidate_ids"])
                mapping[case["id"]] = [
                    spans[pid] if pid in eligible else None for pid in ids
                ]
            arms[arm] = mapping
        reports[scope] = judged(
            dataset,
            dict(version=dataset["version"], split="diagnostic", arms=arms),
            subset=set(arms["rrf_40"]),
        )
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", default="trial-ddiz5q82")
    parser.add_argument("--version")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--rankings", type=Path)
    group.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    os.environ.update(
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1"
    )

    def offline(name, args):
        if name in (
            "socket.connect",
            "socket.sendto",
            "socket.getaddrinfo",
            "socket.gethostbyname",
        ):
            raise RuntimeError("Offline evaluation only")

    sys.addaudithook(offline)
    home = (
        Path(os.environ.get("KNOWGRAPH_HOME", "~/Documents/Study/knowgraph-data"))
        .expanduser()
        .resolve()
    )

    def safe(path):
        path = home / path
        if not path.is_relative_to(home) or path.resolve() != path:
            raise ValueError("Use a physical private path")
        return path

    if args.version and (args.rankings or args.replay):
        from .annotations import load_version

        dataset = load_version(safe(Path("annotations") / args.version))
        if args.replay:
            report = {
                "replay": replay(
                    dataset, safe(Path("recall") / args.trial), safe(Path("benchmark"))
                )
            }
        else:
            report = {
                "judged": judged(dataset, json.loads(safe(args.rankings).read_bytes()))
            }
    elif args.version or args.rankings or args.replay:
        parser.error("Use --version and either --rankings or --replay")
    else:
        trial = safe(Path("recall") / args.trial)
        report = {"diagnostics": diagnostic(trial, safe(Path("benchmark")))}
    dest = safe(Path("evaluation"))
    dest.mkdir(mode=0o700, exist_ok=True)
    folder = Path(mkdtemp(prefix="run-", dir=dest))
    with (folder / "summary.json").open("x") as f:
        json.dump(report, f, allow_nan=False, sort_keys=True, indent=2)
    print(folder.name)


if __name__ == "__main__":
    main()
