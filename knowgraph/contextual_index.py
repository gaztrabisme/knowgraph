"""Immutable, opt-in contextual sidecar. Never writes to the original study index."""

from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import asdict
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic

import numpy as np

from . import (
    contextual_segmentation as seg,
    sentence_align as sa,
    parallel_corpus as pc,
    store,
    annotations as ann,
)
from .parallel_corpus import _check

VERSION = "v1"
ARMS = ("baseline", "structure", "hybrid")
ROOT_SHA = "363ca22e764eab6a3da5e48414eb58cf6f8ccb63b82578f69f3efc802cd36693"
PROPOSALS = "5d740f89a6471640af12e3785a223db1eeb30f3070c901222cfd74ae61784c78"
SCHEMA = """
CREATE TABLE spans(
passage_id TEXT PRIMARY KEY,profile TEXT,level TEXT,ordinal INTEGER,parent_id TEXT,
work_id TEXT,lang TEXT,chapter_id TEXT,edition TEXT,source_sha256 TEXT,start_offset INTEGER,end_offset INTEGER,
title TEXT,section TEXT,heading TEXT,role TEXT,reason TEXT,duplicate INTEGER,recovered INTEGER,provenance TEXT,
unit_ids TEXT,prev_id TEXT,next_id TEXT) WITHOUT ROWID;
CREATE INDEX chapter ON spans(profile,level,work_id,chapter_id,lang,start_offset);
CREATE INDEX by_rank ON spans(profile,level,ordinal);
CREATE INDEX by_parent ON spans(parent_id);
"""
FIELDS = "passage_id profile level ordinal parent_id work_id lang chapter_id edition source_sha256 start_offset end_offset title section heading role reason duplicate recovered provenance unit_ids prev_id next_id".split()
META = "work_id lang chapter_id edition source_sha256 title section duplicate recovered provenance".split()


def root(home=None):
    return pc._root(
        home if home is not None else os.environ.get("KNOWGRAPH_CONTEXT_HOME")
    )


def table(arm, include_recovered=True):
    _check(arm in ARMS and type(include_recovered) is bool)
    return (
        "terms_" + arm + ("" if include_recovered or arm == "baseline" else "_original")
    )


def tables(arm):
    return sorted({table(arm, True), table(arm, False)})


def _original(root):
    vectors = {}
    for path in sorted((root / "index/study_partner/batches").glob("*.npz")):
        with np.load(path, allow_pickle=False) as batch:
            data = batch["vectors"]
            _check(data.shape == (len(batch["ids"]), store.DIM))
            vectors.update(zip(batch["ids"].tolist(), data, strict=True))
    return vectors


def _norm(vector):
    length = np.linalg.norm(vector)
    _check(np.isfinite(length) and length > 1e-6)
    return vector / length


def _span(rows, why, arm, level, parent_id=None):
    start = rows[0]
    record = {key: start[key] for key in META}
    keys = [r["unit_id"] for r in rows]
    roles = list(dict.fromkeys(r["role"] for r in rows))
    role = (
        "qa"
        if {"question", "answer"} <= set(roles)
        else next((r for r in roles if r != "heading"), roles[0])
    )
    pid = pc._id("ctx-" + arm[0] + ("-p" if level == "parent" else ""), VERSION, keys)
    return dict(
        record,
        passage_id=pid,
        profile=arm,
        level=level,
        parent_id=parent_id,
        heading=start["heading"],
        start_offset=start["start_offset"],
        end_offset=rows[-1]["end_offset"],
        role=role,
        reason=why,
        unit_ids=keys,
        prev_id=None,
        next_id=None,
    )


def original_spans(home, by):
    with closing(sa._open(home, True)[0]) as db:
        ids = defaultdict(list)
        for p, u in db.execute(
            "select passage_id,unit_id from membership order by passage_id,start_offset"
        ):
            ids[p].append(u)
        for p in db.execute(
            "select * from passages where eligible=1 order by work_id,lang,start_offset"
        ):
            d = dict(p)
            if d["passage_id"].startswith("s-"):
                continue
            first = by[d["work_id"], d["lang"]][0]
            title = first["title"]
            section = d["title"] or title
            yield dict(
                d,
                title=title,
                section=section,
                heading=section,
                profile="baseline",
                level="child",
                parent_id=d["passage_id"],
                role="baseline",
                reason="original",
                duplicate=False,
                recovered=False,
                provenance="registry",
                unit_ids=ids[d["passage_id"]],
                prev_id=None,
                next_id=None,
            )


def stream(arm, home, by, decisions):
    if arm == "baseline":
        yield from original_spans(home, by)
        return
    for rows in by.values():
        prev = None
        for parent, why, children in seg.partition(rows, arm, decisions=decisions):
            p = _span(parent, why, arm, "parent")
            yield p
            for child, cause in children:
                hit = _span(child, cause, arm, "child", p["passage_id"])
                if prev:
                    if not child[0]["barrier"]:
                        hit["prev_id"] = prev["passage_id"]
                        prev["next_id"] = hit["passage_id"]
                    yield prev
                prev = hit
        if prev:
            yield prev


def write_arm(db, home, stage, arm, docs, by, vectors, decisions):
    for name in tables(arm):
        db.execute(
            f"CREATE VIRTUAL TABLE {name} USING fts5(pid UNINDEXED, work UNINDEXED, lang UNINDEXED, tokens, tokenize='unicode61 remove_diacritics 0')"
        )
    orig = _original(home) if arm == "baseline" else None
    dense = []
    counts = Counter()
    reasons = Counter()
    roles = Counter()
    lengths = []
    last = {}
    covered = set()
    for row in stream(arm, home, by, decisions):
        child = row["level"] == "child"
        uid = row["source_sha256"]
        a, b = row["start_offset"], row["end_offset"]
        text = docs[uid][a:b]
        _check(0 <= a < b <= len(docs[uid]) and text.strip() and pc.simplified(text))
        row["ordinal"] = len(dense) if child else -1
        keys = row["unit_ids"]
        _check(keys)
        row["unit_ids"] = json.dumps(keys, separators=(",", ":"))
        db.execute(
            "insert into spans values (" + ",".join("?" for _ in FIELDS) + ")",
            [row[k] for k in FIELDS],
        )
        counts[row["level"]] += 1
        if not child:
            continue
        _check(last.get(uid, 0) <= a)
        last[uid] = b
        reasons[row["reason"]] += 1
        roles[row["role"]] += 1
        lengths.append(len(text))
        pid = row["passage_id"]
        if orig is not None:
            vec = orig[pid]
        else:
            _check(not covered.intersection(keys))
            covered.update(keys)
            # A normalized sum of the actual revision-pinned sentence vectors.
            vec = np.sum([vectors[k] for k in keys], axis=0, dtype=np.float32)
        dense.append(_norm(vec))
        terms = " ".join(store.keywords(row["section"] + " " + text))
        for name in tables(arm):
            if row["recovered"] and name.endswith("_original"):
                continue
            db.execute(
                f"insert into {name} values (?,?,?,?)",
                (pid, row["work_id"], row["lang"], terms),
            )
        if row["recovered"]:
            counts["recovered"] += 1
    if arm != "baseline":
        _check(covered == vectors.keys())
    np.save(stage / (arm + ".npy"), np.stack(dense).astype("<f4"), allow_pickle=False)
    return dict(
        counts=dict(counts),
        roles=dict(roles),
        boundaries=dict(reasons),
        unit_coverage=len(covered),
        lengths=[int(v) for v in np.percentile(lengths, [0, 25, 50, 75, 95, 100])],
    )


def build(*, home=None, propose=False):
    start = monotonic()
    home = root(home)
    folder = sa.su.directory(home / "contextual")
    target = folder / VERSION
    inputs, _ = sa._metadata(home)
    docs, by, vectors = seg.records(home)
    summary = seg.profile(by, docs, vectors)
    print("formats", seg.stats(summary), flush=True)
    decisions, proof = seg.proposals(home, by, run=propose)
    _check(
        proof["records"] == PROPOSALS and proof["controls_pass"],
        "Review the separate local proposal version before building",
    )
    with TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / VERSION
        stage.mkdir(mode=0o700)
        (stage / "profiles.json").write_bytes(ann._bytes(summary))
        (stage / "decisions.json").write_bytes(ann._bytes(decisions))
        profiles = {}
        with closing(sqlite3.connect(stage / "index.sqlite")) as db, db:
            db.execute("pragma cache_size=-160000")
            db.executescript(SCHEMA)
            for arm in ARMS:
                profiles[arm] = write_arm(
                    db, home, stage, arm, docs, by, vectors, decisions
                )
                print(arm, profiles[arm], round(monotonic() - start, 1), flush=True)
            _check(db.execute("pragma integrity_check").fetchone()[0] == "ok")
        files = {p.name: pc._hash(p) for p in sorted(stage.iterdir())}
        manifest = dict(
            version=VERSION,
            inputs=inputs,
            snapshot=sa.SNAPSHOT,
            quarantine=sa.QUARANTINE,
            profiles=profiles,
            formats=seg.stats(summary),
            domain=asdict(seg.STUDY),
            local=proof,
            files=files,
        )
        path = stage / "manifest.json"
        path.write_bytes(ann._bytes(manifest))
        for p in stage.iterdir():
            p.chmod(0o400)
        digest = pc._hash(path)
        _check(sa._metadata(home)[0] == inputs and (not ROOT_SHA or ROOT_SHA == digest))
        if target.exists():
            _check(
                target.resolve() == target
                and all(
                    pc._hash(sa._private(target / p.name)) == pc._hash(p)
                    for p in stage.iterdir()
                ),
                "Rebuild differs; keep established snapshot",
            )
        else:
            stage.rename(target)
        return dict(
            digest=digest,
            seconds=round(monotonic() - start, 1),
            bytes=sum(p.stat().st_size for p in target.iterdir()),
        )


if __name__ == "__main__":
    import sys

    os.umask(0o077)
    sys.addaudithook(pc._offline)
    print(build())
