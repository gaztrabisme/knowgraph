"""Offline reranking trial. Freeze one pool per item, then score identical candidates.

Use the KB Python environment for freeze, controls and report. E/F use the installed
standalone oMLX interpreter and cached weights. No network services or remote code.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import statistics
import time

MODELS = {
    "ettin": ("cross-encoder/ettin-reranker-150m-v1", "025501c4e0"),
    "bge": ("BAAI/bge-reranker-v2-m3", "953dc6f6f8"),
    "E": ("Qwen/Qwen3-Reranker-0.6B", "e61197ed45024b0ed8a2d74b80b4d909f1255473"),
    "F": ("jinaai/jina-reranker-v3.5-mlx", "3dd4ac901ccdcac85abe3815df0a0aaaf44e4a21"),
}
TASK = (
    "Retrieve the original passage that most directly supports the wording or concept "
    "in the query, even across languages. Prefer exact evidence over broad topical similarity."
)


def cache_path(name):
    repo, rev = MODELS[name]
    root = (
        Path.home()
        / ".cache/huggingface/hub"
        / ("models--" + repo.replace("/", "--"))
        / "snapshots"
    )
    (path,) = root.glob(rev + "*")
    if not (path / "model.safetensors").is_file():
        raise FileNotFoundError(repo)
    return str(path)


def paired_cases():
    """Synthetic cross-language probes. Both short topic cues must exist in source."""
    from .retrieval import read_chunk

    labels = (
        (27, 31, "thiên mục", "天目"),
        (52, 59, "học viên đều như đệ tử", "学员都当作弟子"),
        (79, 90, "Mất và được", "失与得"),
        (100, 115, "Đồ hình Pháp Luân", "法轮大法的标记"),
        (116, 133, "Tẩu hỏa nhập ma", "走火入魔"),
        (145, 167, "Vấn đề sát sinh", "杀生这个问题"),
        (165, 191, "Tịch cốc", "辟谷"),
        (186, 215, "Khí công và thể dục", "气功与体育"),
    )
    result = []
    for lecture, (vi, hans, vi_cue, zh_cue) in enumerate(labels, 2):
        for lang, number, cue, query, group in (
            ("zh-Hans", hans, zh_cue, vi_cue, "vi_to_hans"),
            ("vi", vi, vi_cue, zh_cue, "hans_to_vi"),
        ):
            pid = f"zhuan-falun.{lang}-p{number}-c0"
            passage = read_chunk(pid)
            if (
                not passage
                or passage["chapter_id"] != f"zfl-L{lecture}"
                or cue not in passage["text"]
            ):
                raise ValueError(f"Unconfirmed probe target {pid}")
            result.append(
                dict(
                    group=group,
                    query=query,
                    target_chunk_id=pid,
                    work_filter="zhuan-falun",
                    language_filter=lang,
                )
            )
    return result


def _cases(cases):
    rows = (
        paired_cases()
        if cases is None
        else [json.loads(x) for x in cases.read_text().splitlines() if x.strip()]
    )
    if not rows or any(row["work_filter"] != "zhuan-falun" for row in rows):
        raise ValueError("This diagnostic requires main-text labels")
    return rows


def replay(cases, *, expanded=False):
    """Check the real off-by-default API at both depths. Keep query content private."""
    from collections import Counter
    from .retrieval import search

    rows = _cases(cases)
    work = None if expanded else "zhuan-falun"
    totals = Counter(row["group"] for row in rows)
    counts = {3: Counter(), 5: Counter()}
    modes = set()
    for row in rows:
        for k, hits in counts.items():
            results = search(
                row["query"],
                top_k=k,
                work=work,
                language=row.get("language_filter"),
                reranker="off",
            )
            if len(results) != k:
                raise ValueError("Incomplete interactive result")
            modes.update(r["retrieval_mode"] for r in results)
            if row["target_chunk_id"] in {r["passage_id"] for r in results[:3]}:
                hits[row["group"]] += 1
    if len(modes) != 1 or not modes <= (
        {"hybrid"} if expanded else {"hybrid", "hybrid_main_vectors_only"}
    ):
        raise RuntimeError("Replay requires a stable and complete vector scope")
    return {
        "work": work or "all",
        "mode": modes.pop(),
        "cases": len(rows),
        "groups": dict(totals),
        "hits_at_3": {
            k: {"total": sum(hits.values()), **{g: hits[g] for g in totals}}
            for k, hits in counts.items()
        },
    }


def freeze(folder, cases, *, expanded=False):
    from .ingest import vector_client
    from .retrieval import _dense, _merge, lexical
    from .store import directory, embed

    collection = "study_partner"
    path = directory(collection)
    rows = _cases(cases)
    client = vector_client(path, work=None if expanded else "zhuan-falun")
    vectors = embed([r["query"] for r in rows], query=True)
    pools = []
    for row, vector in zip(rows, vectors, strict=True):
        work = None if expanded else row["work_filter"]
        lang = row.get("language_filter")
        if lang == "zh":
            lang = "zh-Hans"
        ids = lexical(path, row["query"], lang, work, 40)
        dense = _dense(client, vector, lang, work, 40)
        hits = _merge(collection, [ids, dense], "hybrid", 40)
        if len(hits) != 40:
            raise ValueError("Missing candidates")
        pools.append(
            {
                "group": row["group"],
                "query": row["query"],
                "gold": row["target_chunk_id"],
                "ids": [r["passage_id"] for r in hits],
                "langs": [r["lang"] for r in hits],
                "docs": [r["title"] + "\n" + " ".join(r["text"].split()) for r in hits],
            }
        )
    client.close()
    with (folder / "pools.json").open("x") as out:
        json.dump(pools, out, ensure_ascii=False)
    print(
        "frozen", len(pools), sha256((folder / "pools.json").read_bytes()).hexdigest()
    )


def controls():
    from sentence_transformers import CrossEncoder
    import torch

    torch.set_num_threads(4)
    device = os.environ.get("KNOWGRAPH_RANK_DEVICE", "cpu")
    return {
        key: CrossEncoder(
            cache_path(key),
            device=device,
            trust_remote_code=False,
            local_files_only=True,
            max_length=512,
        )
        for key in ("ettin", "bge")
    }


def score(folder, variant, permutation):
    infile = folder / "pools.json"
    fingerprint = sha256(infile.read_bytes()).hexdigest()
    pools = json.loads(infile.read_bytes())
    dest = folder / f"{variant}-{permutation}.jsonl"
    previous = (
        [json.loads(s) for s in dest.read_text().splitlines()] if dest.exists() else []
    )
    if any(r["pool"] != fingerprint for r in previous):
        raise ValueError("Frozen inputs changed")
    if variant == "controls":
        models = controls()
    else:
        from omlx.models.reranker import MLXRerankerModel

        ranker = MLXRerankerModel(cache_path(variant), trust_remote_code=False)
        ranker.load()
    with dest.open("a") as out:
        for i, row in enumerate(pools):
            if i < len(previous):
                continue
            gold = row["gold"]
            ids = row["ids"]
            target = ids.index(gold) if gold in ids else None
            data = {
                "pool": fingerprint,
                "case": i,
                "group": row["group"],
                "rank": {},
                "seconds": {},
            }
            if variant == "controls":
                routes = {
                    "A": "none",
                    "B": "ettin" if row["query"].isascii() else "bge",
                    "C": "bge",
                    "D": "ettin"
                    if row["group"] == "en" and set(row["langs"]) == {"en"}
                    else "bge",
                }
            else:
                routes = {variant: variant}
            orders = {"none": list(range(len(ids)))}
            for label, model in routes.items():
                if target is None:
                    data["rank"][label] = None
                    continue
                if model not in orders:
                    start = time.monotonic()
                    if variant == "controls":
                        order = [
                            int(item["corpus_id"])
                            for item in models[model].rank(
                                row["query"],
                                row["docs"],
                                batch_size=8,
                                show_progress_bar=False,
                            )
                        ]
                    else:
                        positions = list(range(len(ids)))
                        if permutation == "reverse":
                            positions.reverse()
                        elif permutation == "shuffle":
                            random.Random(20261221 + i).shuffle(positions)
                        output = ranker.rerank(
                            row["query"],
                            [row["docs"][j] for j in positions],
                            instruction=TASK,
                            max_length=8192,
                        )
                        order = [positions[j] for j in output.indices]
                    if sorted(order) != list(range(len(ids))):
                        raise ValueError(
                            "Reranker did not return every position exactly once"
                        )
                    orders[model] = order
                    data["seconds"][model] = round(time.monotonic() - start, 4)
                data["rank"][label] = orders[model].index(target) + 1
            print(json.dumps(data), file=out, flush=True)
            print(variant, i + 1, data["rank"], data["seconds"], flush=True)


def report(folder):
    fingerprint = sha256((folder / "pools.json").read_bytes()).hexdigest()
    n = len(json.loads((folder / "pools.json").read_bytes()))
    for path in sorted(folder.glob("*.jsonl")):
        results = [json.loads(s) for s in path.read_text().splitlines()]
        if (
            not results
            or len(results) != n
            or any(
                r["pool"] != fingerprint or r["case"] != i
                for i, r in enumerate(results)
            )
        ):
            print("incomplete", path.name)
            continue
        print(path.name)
        for key in results[0]["rank"]:
            print(
                key,
                {
                    g: [
                        sum(
                            (r["rank"][key] or 99) <= k
                            for r in results
                            if g in ("all", r["group"])
                        )
                        for k in (3, 10, 40)
                    ]
                    for g in ["all", *sorted({r["group"] for r in results})]
                },
            )
        for model in MODELS:
            times = sorted(
                r["seconds"][model] for r in results if model in r["seconds"]
            )
            if times:
                print(model, len(times), statistics.median(times), max(times))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "variant", choices=["freeze", "controls", "E", "F", "report", "replay"]
    )
    parser.add_argument(
        "--expanded",
        action="store_true",
        help="Use a separate all-works experiment without a work filter",
    )
    parser.add_argument(
        "--order", choices=["original", "reverse", "shuffle"], default="original"
    )
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path("../knowledge-base/data/philosophy/eval.jsonl"),
    )
    parser.add_argument(
        "--pairs", action="store_true", help="Use separate bilingual topic probes"
    )
    parser.add_argument(
        "--folder",
        type=Path,
        default=Path(
            os.environ.get("KNOWGRAPH_HOME", "~/Documents/Study/knowgraph-data")
        ).expanduser()
        / "benchmark",
    )
    args = parser.parse_args()
    if args.expanded:
        args.folder = args.folder / "expanded"
    if args.pairs:
        args.folder = args.folder / "pairs"
        args.cases = None
    os.umask(0o077)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    if args.variant == "replay":
        print(json.dumps(replay(args.cases, expanded=args.expanded), sort_keys=True))
        return
    args.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.variant == "freeze":
        freeze(args.folder, args.cases, expanded=args.expanded)
    elif args.variant == "report":
        report(args.folder)
    else:
        score(args.folder, args.variant, args.order)


if __name__ == "__main__":
    main()
