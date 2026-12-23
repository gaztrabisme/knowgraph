"""Offline pool-size and allocation experiment. Never changes runtime search."""

import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import mkdtemp

DEPTHS = (40, 80, 120, 200)
METHODS = ("rrf", "quota", "balanced", "balanced_quota")
LANGS = ("en", "vi", "zh-Hans")
# Historical immutable fingerprints of the complete 40-candidate inputs.
FROZEN = {
    "main": "d100a9e6f1d721d8661de837f87fbebb4981474f5bbab9baaae134968419c08f",
    "main/pairs": "ab59d47bc1ce32370e9dc3b8c4c1d62eb726e04e855c1fbbcced48fc9671dfd6",
    "expanded": "f2902340e82a7cd6c50a4c29b479294f137c8d7cb90398b1e2db68cf3c95755b",
    "expanded/pairs": "2b33bdd8a81a1d87f77f7882433d2f46056677c12faab37f3e61fd1b952f23a5",
}


@dataclass(frozen=True)
class Request:
    query: str
    language: str | None


def request(row):
    language = row.get("language_filter")
    if language == "zh":
        language = "zh-Hans"
    if language is not None and language not in LANGS:
        raise ValueError("Unexpected query filter")
    return Request(row["query"], language)


def fuse(lexical, dense, depth, *, quota=False):
    """Equal channel reservations, deduplicated, then backfilled in RRF order."""
    if depth <= 0:
        raise ValueError("Expected positive candidate count")
    channels = (lexical[:depth], dense[:depth])
    scores = {}
    for channel in channels:
        if len(set(channel)) != len(channel):
            raise ValueError("Duplicate passage within one channel")
        for rank, pid in enumerate(channel, 1):
            scores[pid] = scores.get(pid, 0) + 1 / (60 + rank)
    order = sorted(scores, key=lambda pid: (-scores[pid], pid))
    if not quota:
        return order[:depth]
    reserved = {pid for channel in channels for pid in channel[: depth // 2]}
    chosen = reserved.copy()
    for pid in order:
        if len(chosen) == depth:
            break
        chosen.add(pid)
    return [pid for pid in order if pid in chosen]


def combine(channels, language, method, depth):
    """Requested language always wins over any language balancing policy."""
    if method not in METHODS:
        raise ValueError("Unknown allocation")
    quotas = method.endswith("quota")
    if language is not None or not method.startswith("balanced"):
        return fuse(*channels[language], depth, quota=quotas)
    # One independent list per supported language. Round robin skips exhausted lists.
    ordered = [fuse(*channels[lang], depth, quota=quotas) for lang in LANGS]
    return [ids[i] for i in range(depth) for ids in ordered if i < len(ids)][:depth]


def generate(inputs, path, client, vectors, work, lookup):
    """Input contains only the request and filters. No labels, groups or target IDs."""
    from .retrieval import _dense, lexical

    result = []
    for req, vector in zip(inputs, vectors, strict=True):
        languages = (req.language,) if req.language else (None, *LANGS)
        channels = {}
        for lang in languages:
            lex = lexical(path, req.query, lang, work, max(DEPTHS))
            dense = _dense(client, vector, lang, work, max(DEPTHS))
            for pid in lex + dense:
                found_work, found_language = lookup[pid]
                if (work and found_work != work) or (lang and found_language != lang):
                    raise ValueError("Candidate out of scope")
            channels[lang] = (lex, dense)
        pools = {}
        for depth in DEPTHS:
            for method in METHODS:
                ids = combine(channels, req.language, method, depth)
                if len(ids) != depth or len(set(ids)) != depth:
                    raise ValueError("Incomplete or duplicate pool")
                pools[f"{method}_{depth}"] = ids
        result.append(pools)
    return result


def measure(pools, labels, frozen):
    """Validate the baseline in full order before reporting any comparison."""
    if not len(pools) == len(labels) == len(frozen) or not pools:
        raise ValueError("Case count mismatch")
    hits = {key: Counter() for key in pools[0]}
    counts = Counter()
    for result, row, ref in zip(pools, labels, frozen, strict=True):
        gold = row["target_chunk_id"]
        group = row["group"]
        if (ref["query"], ref["group"], ref["gold"]) != (row["query"], group, gold):
            raise ValueError("Frozen case mismatch")
        if result["rrf_40"] != ref["ids"]:
            raise ValueError("Baseline candidate order changed")
        for g in ("all", group):
            counts[g] += 1
            for key in hits:
                hits[key][g] += int(gold in result[key])
    return dict(total=counts, hits=hits)


def load_ids(trial, scope, method, depth):
    """Return frozen IDs in original case order for a future local reranking run."""
    if scope not in FROZEN or method not in METHODS or depth not in DEPTHS:
        raise ValueError("Unknown experiment")
    report = json.loads((trial / "report.json").read_bytes())[scope]
    data = (trial / scope / "candidates.json").read_bytes()
    if (
        report["baseline"] != FROZEN[scope]
        or sha256(data).hexdigest() != report["sha256"]
    ):
        raise ValueError("Frozen data changed")
    ids = [entry[f"{method}_{depth}"] for entry in json.loads(data)]
    if len(ids) != report["total"]["all"] or any(
        len(row) != depth or len(set(row)) != depth for row in ids
    ):
        raise ValueError("Incomplete or duplicate pool")
    return ids


def run(home, cases, out):
    from .benchmark import _cases
    from .ingest import vector_client
    from .store import database, directory, embed

    path = directory("study_partner")
    with database(path) as db:
        lookup = {
            pid: (work_id, lang)
            for pid, work_id, lang in db.execute(
                "SELECT passage_id,work_id,lang FROM passages"
            ).fetchall()
        }
    if len(lookup) != 36283:
        raise ValueError("Expected original study index")
    sets = {"": _cases(cases), "/pairs": _cases(None)}
    inputs = {suffix: [request(row) for row in rows] for suffix, rows in sets.items()}
    # Preserve the original query batches for numerical parity.
    vectors = {
        s: embed([q.query for q in reqs], query=True) for s, reqs in inputs.items()
    }
    report = {}
    for scope, work in (("main", "zhuan-falun"), ("expanded", None)):
        client = vector_client(path, work=work)
        try:
            for suffix, requests in inputs.items():
                key = scope + suffix
                folder = out / key
                folder.mkdir(mode=0o700, parents=True)
                pools = generate(requests, path, client, vectors[suffix], work, lookup)
                # Only write IDs. No queries, source text, judgments or groups are included.
                target = folder / "candidates.json"
                with target.open("x") as f:
                    json.dump(pools, f, separators=(",", ":"))
                digest = sha256(target.read_bytes()).hexdigest()
                previous = (
                    home
                    / "benchmark"
                    / key.removeprefix("main").lstrip("/")
                    / "pools.json"
                )
                raw = previous.read_bytes()
                if sha256(raw).hexdigest() != FROZEN[key]:
                    raise ValueError("Baseline artifact changed")
                report[key] = dict(
                    sha256=digest,
                    baseline=FROZEN[key],
                    **measure(pools, sets[suffix], json.loads(raw)),
                )
                print(
                    key,
                    digest,
                    {k: v["all"] for k, v in report[key]["hits"].items()},
                    flush=True,
                )
        finally:
            client.close()
    with (out / "report.json").open("x") as f:
        json.dump(report, f, indent=2, sort_keys=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path("../knowledge-base/data/philosophy/eval.jsonl"),
    )
    args = parser.parse_args()
    os.umask(0o077)
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        QDRANT__TELEMETRY_DISABLED="true",
    )
    attempts = []

    def offline(name, args):
        if name in (
            "socket.getaddrinfo",
            "socket.connect",
            "socket.sendto",
            "socket.gethostbyname",
        ):
            attempts.append(name)
            raise RuntimeError("Network disabled")

    sys.addaudithook(offline)
    home = (
        Path(os.environ.get("KNOWGRAPH_HOME", "~/Documents/Study/knowgraph-data"))
        .expanduser()
        .resolve()
    )
    root = home / "recall"
    if root.is_symlink():
        raise ValueError("Unsafe result directory")
    root.mkdir(mode=0o700, exist_ok=True)
    out = Path(mkdtemp(prefix="trial-", dir=root))
    print(out.name, flush=True)
    run(home, args.cases, out)
    if attempts:
        raise RuntimeError("Network attempt observed")
    print("Socket attempts 0")


if __name__ == "__main__":
    main()
