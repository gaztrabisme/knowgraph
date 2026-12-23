"""Read-only, explicit contextual index. All citations rehydrate from exact source intervals."""

from contextlib import closing
from functools import lru_cache
import json
import sqlite3
from threading import RLock

import numpy as np

from . import (
    contextual_index as idx,
    contextual_groups as groups,
    parallel_corpus as pc,
    sentence_align as sa,
    store,
)
from .parallel_corpus import _check

LOCK = RLock()


def _path(home):
    return idx.root(home) / "contextual" / idx.VERSION


def _validated(home):
    root = idx.root(home)
    path = _path(root)
    manifest = sa._private(path / "manifest.json")
    _check(pc._hash(manifest) == idx.ROOT_SHA, "Unavailable contextual release")
    data = json.loads(manifest.read_bytes())
    for name, digest in data["files"].items():
        _check(pc._hash(sa._private(path / name)) == digest, "Context index changed")
    _check(data["snapshot"] == sa.SNAPSHOT and data["quarantine"] == sa.QUARANTINE)
    _check(pc._hash(sa._private(root / "sentences/alignment.sqlite")) == sa.SNAPSHOT)
    _check(
        pc._hash(sa._private(root / "sentences/audit/quarantine.json")) == sa.QUARANTINE
    )
    inputs, recovery = _check_sources(root, sa.SNAPSHOT)
    _check(data["inputs"] == inputs)
    return path, recovery, data


@lru_cache(4)
def _check_sources(home, digest):
    return sa._metadata(home)


def available(*, home=None):
    try:
        _validated(home)
        return True
    except (OSError, ValueError, KeyError):
        return False


def _connect(path):
    db = sqlite3.connect(
        (path / "index.sqlite").as_uri() + "?mode=ro&immutable=1", uri=True
    )
    db.row_factory = sqlite3.Row
    db.execute("pragma trusted_schema=OFF")
    db.execute("pragma query_only=ON")
    return db


def _guard(profile, collection):
    _check(
        profile in idx.ARMS and collection == "study_partner",
        "Unsupported profile or collection",
    )


def _hydrate(raw, home, recovery):
    if raw is None:
        return None
    row = dict(raw)
    wid, lang = row["work_id"], row["lang"]
    source = pc.DATA / f"markdown/philosophy/{wid}.{lang}.md"
    if row["recovered"]:
        meta = recovery[wid, lang]
        source = idx.root(home) / "sentences/recovery" / meta["source_path"]
        _check(meta["source_sha256"] == row["source_sha256"])
    doc = pc._document(source, row["source_sha256"], pc._stamped(source))
    a, b = row["start_offset"], row["end_offset"]
    _check(0 <= a < b <= len(doc))
    literal = doc[a:b]
    _check(literal.strip() and pc.simplified(literal))
    row.update(
        unit_ids=json.loads(row["unit_ids"]),
        text=literal,
        collection="study_partner",
        duplicate=bool(row["duplicate"]),
        recovered=bool(row["recovered"]),
        verified=True,
    )
    row.pop("ordinal")
    return row


def _find(db, pid, profile, home, recovery, level="child"):
    if not pid:
        return None
    return _hydrate(
        db.execute(
            "select * from spans where passage_id=? and profile=? and level=?",
            (pid, profile, level),
        ).fetchone(),
        home,
        recovery,
    )


def read_chunk(passage_id, *, collection="study_partner", profile="hybrid", home=None):
    _guard(profile, collection)
    path, rec, _ = _validated(home)
    with closing(_connect(path)) as db:
        return _find(db, passage_id, profile, home, rec)


def get_chapter(
    work_id, chapter_id, *, collection="study_partner", profile="hybrid", home=None
):
    _guard(profile, collection)
    path, rec, _ = _validated(home)
    with closing(_connect(path)) as db:
        return [
            _hydrate(r, home, rec)
            for r in db.execute(
                "select * from spans where profile=? and level='child' and work_id=? and chapter_id=? order by lang,start_offset",
                (profile, work_id, chapter_id),
            )
        ]


def iter_chunks(
    *, collection="study_partner", profile="hybrid", home=None, include_recovered=True
):
    _guard(profile, collection)
    path, rec, _ = _validated(home)
    with closing(_connect(path)) as db:
        for r in db.execute(
            "select * from spans where profile=? and level='child' order by ordinal",
            (profile,),
        ):
            if include_recovered or not r["recovered"]:
                yield _hydrate(r, home, rec)


def context(passage_id, *, collection="study_partner", profile="hybrid", home=None):
    _guard(profile, collection)
    root = idx.root(home)
    path, rec, _ = _validated(root)
    with closing(_connect(path)) as db:
        hit = _find(db, passage_id, profile, root, rec)
        if not hit:
            return None
        parent = (
            hit
            if profile == "baseline"
            else _find(db, hit["parent_id"], profile, root, rec, "parent")
        )
        before = _find(db, hit["prev_id"], profile, root, rec)
        after = _find(db, hit["next_id"], profile, root, rec)
        a = hit["start_offset"] - parent["start_offset"]
        _check(a >= 0 and parent["text"][a : a + len(hit["text"])] == hit["text"])
    if profile == "baseline":
        units = sa.lookup(passage_id, home=root)["units"]
    else:
        db, mapping, blocked = sa._open(root, True)
        with closing(db):
            units = [
                next(sa._read(root, db, mapping, blocked, pid=uid, unit_only=True))
                for uid in hit["unit_ids"]
            ]
        _check(
            all(
                r["source"]["source_sha256"] == hit["source_sha256"]
                and hit["start_offset"]
                <= r["source"]["start_offset"]
                < r["source"]["end_offset"]
                <= hit["end_offset"]
                for r in units
            )
        )
    return dict(
        source=hit,
        parent=parent,
        before=before,
        after=after,
        units=units,
        group=groups.expand(hit, root, rec),
    )


def group(passage_id, *, collection="study_partner", profile="hybrid", home=None):
    """Return a larger literal exchange or verse section, only when attested."""
    _guard(profile, collection)
    root = idx.root(home)
    path, rec, _ = _validated(root)
    with closing(_connect(path)) as db:
        hit = _find(db, passage_id, profile, root, rec)
    return groups.expand(hit, root, rec) if hit else None


@lru_cache(6)
def _matrix(path, profile, digest):
    vectors = np.load(path / (profile + ".npy"), allow_pickle=False, mmap_mode="r")
    with closing(_connect(path)) as db:
        rows = list(
            db.execute(
                "select passage_id,lang,work_id,recovered from spans where profile=? and level='child' order by ordinal",
                (profile,),
            )
        )
    _check(vectors.shape == (len(rows), store.DIM))
    ids, langs, works, extra = zip(*rows, strict=True)
    return (
        vectors,
        ids,
        np.asarray(langs),
        np.asarray(works, dtype=object),
        np.asarray(extra, dtype=bool),
    )


def _dense(data, q, language, work, include, depth):
    vectors, ids, langs, works, extra = data
    q = np.asarray(q, dtype=np.float32)
    _check(q.shape == (store.DIM,) and np.isfinite(q).all())
    mask = np.ones(len(ids), dtype=bool) if include else ~extra
    if language:
        mask &= langs == language
    if work:
        mask &= works == work
    scores = vectors @ idx._norm(q)
    selected = np.flatnonzero(mask)
    if not len(selected):
        return []
    if len(selected) > depth:
        floor = np.partition(scores[selected], -depth)[-depth]
        selected = selected[scores[selected] >= floor]
    return [
        ids[i] for i in sorted(selected, key=lambda j: (-scores[j], ids[j]))[:depth]
    ]


def _lexical(db, query, language, work, profile, include, depth):
    tokens = list(dict.fromkeys(store.keywords(query)))[:64]
    if not tokens:
        return []
    table = idx.table(profile, include)
    predicate = f"{table} MATCH ?"
    args = [" OR ".join('"' + t + '"' for t in tokens)]
    for key, val in (("lang", language), ("work", work)):
        if val is not None:
            predicate += " and " + key + "=?"
            args.append(val)
    return [
        r[0]
        for r in db.execute(
            f"select pid from {table} where {predicate} order by rank,pid limit ?",
            (*args, depth),
        )
    ]


def search(
    query,
    *,
    collection="study_partner",
    top_k=5,
    language=None,
    work=None,
    profile="hybrid",
    home=None,
    include_recovered=True,
    query_vector=None,
):
    _guard(profile, collection)
    _check(type(top_k) is int and 1 <= top_k <= 100 and type(include_recovered) is bool)
    if language == "zh":
        language = "zh-Hans"
    if (
        not isinstance(query, str)
        or not query.strip()
        or (language is not None and language not in pc.LANGUAGES)
    ):
        return []
    path, rec, _ = _validated(home)
    depth = max(40, top_k)
    if query_vector is None:
        with LOCK:
            query_vector = store.embed([query], query=True)[0]
    matrix = _matrix(path, profile, idx.ROOT_SHA)
    dense = _dense(matrix, query_vector, language, work, include_recovered, depth)
    with closing(_connect(path)) as db:
        lexical = _lexical(db, query, language, work, profile, include_recovered, depth)
        scores = {}
        for candidates in (lexical, dense):
            for rank, pid in enumerate(candidates, 1):
                scores[pid] = scores.get(pid, 0) + 1 / (60 + rank)
        chosen = sorted(scores, key=lambda k: (-scores[k], k))[:top_k]
        return [
            dict(
                _find(db, pid, profile, home, rec),
                score=scores[pid],
                retrieval_mode="contextual_" + profile,
                reranker="off",
            )
            for pid in chosen
        ]


def audit(*, home=None):
    """Replay source order, every Gate A read and the complete partition on disk."""
    from collections import Counter, defaultdict
    from .partner import gate_a

    home = idx.root(home)
    path, rec, data = _validated(home)
    sentence = sa._open(home, True)[0]
    report = {}
    with closing(sentence), closing(_connect(path)) as db:
        _check(db.execute("pragma integrity_check").fetchone()[0] == "ok")
        units = {
            r[0]: tuple(r)[1:]
            for r in sentence.execute(
                "select unit_id,source_sha256,start_offset,end_offset,chapter_id,duplicate from units"
            )
        }
        eligible = {
            p[0]
            for p in sentence.execute(
                "select passage_id from passages where eligible=1 and passage_id not like 's-%'"
            )
        }
        for arm in idx.ARMS:
            counts = Counter()
            by_lang = Counter()
            checks = set()
            visited = set()
            members = defaultdict(list)
            parents = {}
            for row in db.execute(
                "select * from spans where level='parent' and profile=?", (arm,)
            ):
                p = _hydrate(row, home, rec)
                parents[p["passage_id"]] = p
            last = None
            for raw in db.execute(
                "select * from spans where level='child' and profile=? order by ordinal",
                (arm,),
            ):
                r = _hydrate(raw, home, rec)
                pid = r["passage_id"]

                def read(key, collection):
                    _check(collection == "study_partner")
                    return _find(db, key, arm, home, rec)

                _check(gate_a(r, read) is not None, "Unverified citation")
                counts["gate_a"] += 1
                by_lang[r["lang"]] += 1
                _check(pid not in visited)
                visited.add(pid)
                if arm == "baseline":
                    continue
                if r["prev_id"]:
                    _check(
                        last is not None
                        and last["next_id"] == pid
                        and r["prev_id"] == last["passage_id"]
                        and all(
                            r[k] == last[k]
                            for k in ("chapter_id", "source_sha256", "duplicate")
                        )
                        and last["end_offset"] <= r["start_offset"]
                    )
                elif last:
                    _check(last["next_id"] is None)
                last = r
                parent = parents[r["parent_id"]]
                _check(all(r[k] == parent[k] for k in idx.META))
                a = r["start_offset"] - parent["start_offset"]
                _check(a >= 0 and r["text"] == parent["text"][a : a + len(r["text"])])
                counts["nested"] += 1
                counts["strictly_expanded"] += int(len(parent["text"]) > len(r["text"]))
                counts["tiny"] += int(len(r["text"]) < 20)
                members[r["parent_id"]].extend(r["unit_ids"])
                cursor = r["start_offset"]
                for key in r["unit_ids"]:
                    digest, a, b, ch, duplicate = units[key]
                    _check(
                        key not in checks
                        and digest == r["source_sha256"]
                        and ch == r["chapter_id"]
                        and duplicate == r["duplicate"]
                    )
                    checks.add(key)
                    _check(
                        cursor <= a < b <= r["end_offset"]
                        and not r["text"][
                            cursor - r["start_offset"] : a - r["start_offset"]
                        ].strip()
                    )
                    cursor = b
                _check(cursor == r["end_offset"])
            if arm == "baseline":
                _check(visited == eligible)
            else:
                _check(
                    last["next_id"] is None
                    and checks == units.keys()
                    and members.keys() == parents.keys()
                )
                _check(all(members[k] == p["unit_ids"] for k, p in parents.items()))
            matrix = _matrix(path, arm, idx.ROOT_SHA)[0]
            _check(
                len(matrix) == len(visited)
                and np.isfinite(matrix).all()
                and np.max(np.abs(np.linalg.norm(matrix, axis=1) - 1)) < 1e-5
            )
            _check(
                db.execute("select count(*) from " + idx.table(arm)).fetchone()[0]
                == len(matrix)
            )
            report[arm] = dict(
                counts=counts,
                languages=by_lang,
                units=len(checks),
                parents=len(parents),
            )
    return dict(
        version=idx.VERSION,
        digest=idx.ROOT_SHA,
        formats=data["formats"],
        profiles=report,
    )
