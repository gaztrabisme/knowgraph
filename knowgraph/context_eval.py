"""M9 deterministic offline interval probes. No scores or evaluation labels are published."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
import math
import os
from statistics import median
from time import perf_counter
from . import (
    annotations as ann,
    calibration_sample as sample,
    sentence_align as sa,
    parallel_corpus as pc,
)
from .partner import home_dir, simplified
from .parallel_reader import private
from .goose import local_only

SEED = "context-intervals-m9-v1"
FROZEN = "d62aff57d4ddd08c6939229abbf0d8af5dc1b8924d365b54fe752704b1a6a7cb"
LANGS = ("vi", "en", "zh-Hans")
ARMS = ("baseline", "structure", "hybrid")


def require(ok):
    if not ok:
        raise ValueError("M9 probe integrity check failed")


def exclude(home):
    root = home / "calibration"
    cards = sample.read_packet(root)
    proof = json.loads(sample._pinned(root, "private.json", sample.PRIVATE))
    identities = set()
    forbidden = defaultdict(list)
    texts = set()
    for c in cards:
        pair = proof["items"][c["id"]]
        if pair["control"]:
            continue
        for side in ("a", "b"):
            unit = pair[side]
            identities.add(unit["unit_id"])
            forbidden[unit["source_sha256"]].append(
                (unit["start_offset"], unit["end_offset"])
            )
            texts.add(ann._norm(c[side]))
    require(len(identities) == 72)
    for version in (ann.PILOT, ann.HISTORICAL):
        raw = ann.load_version(home / "annotations" / version)
        for span in raw["spans"]:
            forbidden[span["source_sha256"]].append(
                (span["start_offset"], span["end_offset"])
            )
    return identities, forbidden, texts


def eligible(unit, excluded):
    ids, forbidden, texts = excluded
    return (
        unit["unit_id"] not in ids
        and not any(
            a < unit["end_offset"] and b > unit["start_offset"]
            for a, b in forbidden[unit["source_sha256"]]
        )
        and ann._norm(unit["text"]) not in texts
        and simplified(unit["text"])
    )


def cue(unit):
    raw = unit["text"]
    if unit["lang"] == "zh-Hans":
        import re

        tokens = re.findall("[\u3400-\u9fff]", raw)
        n = 9
    else:
        tokens = raw.split()
        n = 6
    length = min(len(tokens), n)
    start = (len(tokens) - length) // 2
    if not length:
        return ""
    if unit["lang"] == "zh-Hans":
        # Keep punctuation between the selected Han characters.
        spans = list(re.finditer("[\u3400-\u9fff]", raw))
        return " ".join(
            raw[spans[start].start() : spans[start + length - 1].end()].split()
        )
    return " ".join(tokens[start : start + length])


def source(home):
    excluded = exclude(home)
    db, recovered, blocked = sa._open(home, True)
    with closing(db):
        bad = set()
        memberships = defaultdict(set)
        for pid, uid, visible in db.execute(
            "select passage_id,unit_id,eligible from membership join passages using(passage_id)"
        ):
            if not visible:
                bad.add(uid)
            else:
                memberships[uid].add(pid)
        texts = {}
        units = {}
        candidates = defaultdict(list)
        prev = None
        for r in db.execute("select * from units order by source_sha256,start_offset"):
            s = dict(r)
            uid = s["unit_id"]
            last = prev
            prev = None
            if (
                uid in bad
                or s["duplicate"]
                or not memberships[uid]
                or s["kind"] == "heading"
                or (s["work_id"], s["lang"]) in recovered
            ):
                continue
            key = s["source_sha256"]
            if key not in texts:
                path = pc.DATA / f"markdown/philosophy/{s['work_id']}.{s['lang']}.md"
                texts[key] = pc._document(path, key, pc._stamped(path))
            raw = texts[key][s["start_offset"] : s["end_offset"]]
            if not raw.strip() or len(raw) > 520:
                continue
            s["text"] = raw
            if not eligible(s, excluded):
                continue
            phrase = cue(s)
            if len(phrase) < (5 if s["lang"] == "zh-Hans" else 12) or len(phrase) > 120:
                continue
            s["cue"] = phrase
            units[uid] = s
            prev = s
            candidates[s["lang"], s["kind"]].append((uid, uid, uid))
            if (
                last
                and last["source_sha256"] == key
                and last["chapter_id"] == s["chapter_id"]
                and not memberships[last["unit_id"]] & memberships[uid]
            ):
                gap = texts[key][last["end_offset"] : s["start_offset"]]
                if (
                    not gap.strip()
                    and len(gap) < 16
                    and s["start_offset"] >= last["end_offset"]
                ):
                    candidates[s["lang"], "boundary"].append(
                        (last["unit_id"], uid, last["unit_id"])
                    )
        for u, t, block in db.execute(
            """select e.unit_id,e.target_id,e.block_id from edges e join slots s on s.unit_id=e.unit_id and s.target_lang=e.target_lang where e.relation='1:1' and s.status='proposed'"""
        ):
            if block in blocked or u not in units or t not in units:
                continue
            a, b = units[u], units[t]
            if a["work_id"] == b["work_id"] and a["lang"] != b["lang"]:
                candidates[a["lang"], b["lang"]].append((u, u, t))
    return select(candidates, units, texts)


def select(candidates, units, texts):
    used = set()
    rows = []
    queries = set()
    counts = Counter()
    rank = {}
    for key, options in candidates.items():
        rank[key] = sorted(options, key=lambda c: ann._digest([SEED, *c]))

    def pick(lang, group, options, preferred=None):
        for kind in options:
            available = rank.get((lang, kind), [])
            best = None
            for x in available:
                if not used.isdisjoint(x):
                    continue
                u, e, q = map(units.__getitem__, x)
                if ann._norm(q["cue"]) in queries:
                    continue
                priority = (
                    int(preferred and u["kind"] != preferred or 0),
                    counts[(lang, group, u["work_id"])],
                )
                if best is None or priority < best[0]:
                    best = (priority, x)
                if priority == (0, 0):
                    break
            if best is None:
                continue
            _, x = best
            used.update(x)
            u, e, q = map(units.__getitem__, x)
            counts[(lang, group, u["work_id"])] += 1
            queries.add(ann._norm(q["cue"]))
            doc = u["source_sha256"]
            a, b = u["start_offset"], e["end_offset"]
            literal = texts[doc][a:b]
            rows.append(
                dict(
                    id=ann._digest([SEED, *x])[:20],
                    group=group,
                    language=lang,
                    kind=u["kind"],
                    work=u["work_id"],
                    units=list(dict.fromkeys(x[:2])),
                    source_sha256=doc,
                    start=a,
                    end=b,
                    text=literal,
                    query=q["cue"],
                    query_language=q["lang"],
                    query_unit=q["unit_id"],
                )
            )
            return
        raise ValueError("Insufficient inventory " + lang + " " + group)

    for lang in LANGS:
        for i in range(8):
            pick(
                lang,
                "structure",
                ("verse", "question", "answer")
                if i % 2 == 0
                else ("question", "answer"),
            )
        for i in range(8):
            pick(lang, "boundary", ("boundary",))
        for other in LANGS:
            if other == lang:
                continue
            for pref in ("prose", "question", "answer", "verse"):
                pick(lang, "cross", (other,), pref)
        for i in range(8):
            pick(lang, "prose", ("prose",))
    require(len(rows) == len(queries) == 96)
    return sorted(rows, key=lambda r: r["id"])


def write(file, value):
    data = ann._bytes(value)
    if file.exists():
        require(sa._private(file).read_bytes() == data)
    else:
        with file.open("xb") as f:
            f.write(data)
        file.chmod(0o400)
    return sha256(data).hexdigest()


def freeze(home):
    folder = private(private(home / "evaluation") / "context-m9")
    rows = source(home)
    obj = dict(
        seed=SEED,
        release=sa.SNAPSHOT,
        quarantine=sa.QUARANTINE,
        barred=sample.PRIVATE,
        rows=rows,
    )
    if FROZEN:
        require(ann._digest(obj) == FROZEN)
    checksum = write(folder / "probes.json", obj)
    return dict(
        sha256=checksum,
        works=len({r["work"] for r in rows}),
        counts=dict(Counter(r["group"] for r in rows)),
        languages=dict(Counter(r["language"] for r in rows)),
        kinds=dict(Counter(r["kind"] for r in rows)),
        cross=dict(Counter(r["kind"] for r in rows if r["group"] == "cross")),
    )


def coverage(row, hits):
    a, b = row["start"], row["end"]
    require(len(hits) <= 3 and b > a and len(row["text"]) == b - a)
    intervals = []
    complete = []
    for rank, item in enumerate(hits, 1):
        require(item["lang"] == row["language"] and not item.get("recovered"))
        lo, hi = item["start_offset"], item["end_offset"]
        require(hi > lo >= 0 and hi - lo == len(item["text"]))
        if (
            row["source_sha256"] != item["source_sha256"]
            or row["work"] != item["work_id"]
        ):
            continue
        start = max(a, lo)
        end = min(b, hi)
        if end <= start:
            continue
        require(row["text"][start - a : end - a] == item["text"][start - lo : end - lo])
        intervals.append((start, end))
        if start == a and end == b:
            complete.append((hi - lo - (b - a), rank))
    n = 0
    cursor = a
    for start, end in sorted(intervals):
        n += max(0, end - max(cursor, start))
        cursor = max(cursor, end)
    return dict(
        complete=bool(complete),
        excess=min(complete)[0] if complete else None,
        coverage=n / (b - a),
        union=n == b - a,
    )


def stats(rows):
    times = sorted(r["ms"] for r in rows)
    require(times)
    full = [r for r in rows if r["complete"]]
    return dict(
        n=len(rows),
        full=len(full),
        union=sum(r["union"] for r in rows),
        percent=round(sum(r["coverage"] for r in rows) / len(rows) * 100, 5),
        excess=median(r["excess"] for r in full) if full else None,
        median_ms=round(median(times), 3),
        p95_ms=round(times[math.ceil(0.95 * len(rows)) - 1], 3),
    )


def summarize(rows):
    report = {}
    for f in ("all", "regular", "boundary", "cross", "structure", "prose", *LANGS):
        chosen = [
            row
            for row in rows
            if f == "all"
            or (row["group"] != "boundary" and f in ("regular", row["language"]))
            or row["group"] == f
        ]
        report[f] = {k: stats([r[k] for r in chosen]) for k in ARMS}
    common = [r for r in rows if all(r[k]["complete"] for k in ARMS)]
    excess = {
        k: median(r[k]["excess"] for r in common) if common else None for k in ARMS
    }
    gates = {}
    for prior in ARMS[:-1]:
        gates[prior] = dict(
            regular=report["regular"]["hybrid"]["full"]
            > report["regular"][prior]["full"],
            languages=all(
                report[k]["hybrid"]["full"] >= report[k][prior]["full"] for k in LANGS
            ),
            coverage=report["all"]["hybrid"]["percent"]
            >= report["all"][prior]["percent"],
            excess=bool(common) and excess["hybrid"] <= excess[prior] * 1.10,
            latency=report["all"]["hybrid"]["p95_ms"]
            <= report["all"][prior]["p95_ms"] * 2,
        )
    return dict(
        metrics=report,
        shared=len(common),
        common_excess=excess,
        gates=gates,
        eligible=all(all(g.values()) for g in gates.values()),
    )


def run(home):
    from . import contextual, store

    folder = private(home / "evaluation" / "context-m9")
    raw = sa._private(folder / "probes.json").read_bytes()
    require(sha256(raw).hexdigest() == FROZEN)
    probes = json.loads(raw)["rows"]
    start = perf_counter()
    vectors = store.embed([r["query"] for r in probes], query=True)
    embed_ms = round((perf_counter() - start) * 1000)

    def call(arm, row, v):
        return contextual.search(
            row["query"],
            language=row["language"],
            work=None,
            top_k=3,
            include_recovered=False,
            profile=arm,
            query_vector=v,
            home=home,
        )

    for arm in ARMS:
        call(arm, probes[0], vectors[0])
    result = []
    for i, (row, vec) in enumerate(zip(probes, vectors, strict=True)):
        item = {k: row[k] for k in ("id", "group", "language")}
        for j in range(3):
            arm = ARMS[(i + j) % 3]
            before = perf_counter()
            hits = call(arm, row, vec)
            elapsed = (perf_counter() - before) * 1000
            item[arm] = {
                **coverage(row, hits),
                "ms": elapsed,
                "passages": [h["passage_id"] for h in hits],
            }
        result.append(item)
    summary = dict(probes=FROZEN, embedding_ms=embed_ms, **summarize(result))
    record = dict(summary=summary, observations=result)
    checksum = write(folder / (ann._digest(record) + ".json"), record)
    return dict(sha256=checksum, **summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["freeze", "run"])
    args = parser.parse_args()
    local_only()
    os.umask(0o077)
    print(
        json.dumps(
            (freeze if args.action == "freeze" else run)(home_dir()), sort_keys=True
        )
    )


if __name__ == "__main__":
    main()
