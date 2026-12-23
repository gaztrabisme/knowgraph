"""Offline three-language proposals. Only explicit reciprocal edges are evidence."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from hashlib import file_digest, sha256
from itertools import combinations
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import unicodedata

import numpy as np

from .ingest import REGISTRY_SHA256, study_rows
from .partner import home_dir, simplified
from .store import COLUMNS, DIM, LANGUAGES, REVISION, check_vector_model, database

DATA = Path(__file__).resolve().parents[2] / "knowledge-base/data"
VERSION = "parallel-1"
SCALE = 1_000_000


def _check(ok, msg="Stale or invalid parallel corpus"):
    if not ok:
        raise ValueError(msg)


def _id(kind, *parts):
    return (
        kind
        + "-"
        + sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()[:24]
    )


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


@dataclass(frozen=True)
class Edge:
    x: int
    y: int
    similarity: int
    forward: int
    reverse: int
    neighbors: int
    seed: bool

    @property
    def quality(self):
        return (
            self.similarity
            - 400_000
            + min(self.forward, self.reverse, 50_000)
            + self.neighbors * 20_000
        )


@dataclass(frozen=True)
class Block:
    x: int
    y: int
    n: int
    m: int
    edges: tuple[Edge, ...]
    score: int


def _outside(scores):
    """Best competitor outside the immediate boundary neighborhood, row-wise."""
    best = np.full_like(scores, -SCALE)
    if scores.shape[1] > 2:
        best[:, 2:] = np.maximum.accumulate(scores[:, :-2], axis=1)
        right = np.maximum.accumulate(scores[:, :1:-1], axis=1)[:, ::-1]
        best[:, :-2] = np.maximum(best[:, :-2], right)
    # A single short document has no independent competitor.
    best[best == -SCALE] = 0
    return best


def _ordered_neighbors(good):
    """For each pair, check both sides against one- or two-step neighbors."""
    rows, cols = good.shape
    previous = np.zeros_like(good)
    following = np.zeros_like(good)
    for dx in (1, 2):
        for dy in (1, 2):
            if dx >= rows or dy >= cols:
                continue
            previous[dx:, dy:] |= good[:-dx, :-dy]
            following[:-dx, :-dy] |= good[dx:, dy:]
    return previous.astype("int8") + following.astype("int8")


def evidence(left, right, cosine, signals=None):
    """Language-local competition, ties and sequence support before path selection."""
    _check(cosine.shape == (len(left), len(right)) and np.isfinite(cosine).all())
    s = np.rint(cosine * SCALE).astype(np.int32)
    eligible = (
        np.asarray([r["eligible"] for r in left], bool)[:, None]
        & np.asarray([r["eligible"] for r in right], bool)[None, :]
    )
    s[~eligible] = -SCALE
    a = s - _outside(s)
    b = s - _outside(s.T).T
    dx = s.max(axis=1, keepdims=True) - s
    dy = s.max(axis=0, keepdims=True) - s
    support = (
        (s >= 660000) & (a >= -12000) & (b >= -12000) & (dx <= 36000) & (dy <= 36000)
    )
    # A repeat in the same edition is unsafe even if tied passages are adjacent.
    support &= np.array([not r["repeat"] for r in left])[:, None]
    support &= np.array([not r["repeat"] for r in right])[None, :]
    core = (
        support
        & (s >= 690000)
        & (a >= 3000)
        & (b >= 3000)
        & (dx <= 16000)
        & (dy <= 16000)
    )
    near = _ordered_neighbors(core)
    if signals is not None:
        signals.extend((s, a, b, dx, dy, near))
    seed = core & ((near > 0) | ((a >= 25000) & (b >= 25000)))
    return {
        (int(i), int(j)): Edge(
            int(i),
            int(j),
            int(s[i, j]),
            int(a[i, j]),
            int(b[i, j]),
            int(near[i, j]),
            bool(seed[i, j]),
        )
        for i, j in zip(*np.nonzero(support))
    }


def blocks(edges):
    """Admit only directly supported, contiguous, connected bilingual blocks."""
    for i, j in sorted(edges):
        for n, m in (
            (1, 1),
            (1, 2),
            (2, 1),
            (2, 2),
            (1, 3),
            (3, 1),
            (2, 3),
            (3, 2),
            (3, 3),
        ):
            if (i + n - 1, j + m - 1) not in edges:
                continue
            cells = tuple(
                edges[x, y]
                for x in range(i, i + n)
                for y in range(j, j + m)
                if (x, y) in edges
            )
            if len(cells) < n + m - 1 or not any(e.seed for e in cells):
                continue
            xs = {i}
            ys = {j}
            for _ in range(n + m):
                old = len(xs) + len(ys)
                for e in cells:
                    if e.x in xs or e.y in ys:
                        xs.add(e.x)
                        ys.add(e.y)
                if len(xs) + len(ys) == old:
                    break
            if len(xs) != n or len(ys) != m:
                continue
            # Score each member once per side, not once for every possible link.
            score = sum(max(e.quality for e in cells if e.x == x) for x in xs)
            score += sum(max(e.quality for e in cells if e.y == y) for y in ys)
            score -= 155000 * (n + m - 2)
            yield Block(i, j, n, m, cells, score)


def chain(candidates, rows, cols):
    """Maximum-weight noncrossing chain with skips, using a prefix-maximum tree."""
    starts = defaultdict(list)
    for candidate in candidates:
        starts[candidate.x].append(candidate)
    pending = defaultdict(list)
    best = [(0, 0)] * (cols + 1)
    nodes = [None]

    def prefix(k):
        result = (0, 0)
        while k:
            result = max(result, best[k])
            k -= k & -k
        return result

    for i in range(rows + 1):
        for k, entry in pending.pop(i, []):
            while k <= cols:
                best[k] = max(best[k], entry)
                k += k & -k
        for block in starts.get(i, ()):
            score, prev = prefix(block.y)
            nodes.append((block, -prev))
            pending[i + block.n].append(
                (block.y + block.m, (score + block.score, 1 - len(nodes)))
            )
    path = []
    cursor = -prefix(cols)[1]
    while cursor:
        block, cursor = nodes[cursor]
        path.append(block)
    return path[::-1]


def _default(row, targets):
    if not row["eligible"]:
        return "withheld", "source_script"
    if not targets:
        return "missing", "language_absent"
    if not any(x["eligible"] for x in targets):
        return "withheld", "target_script"
    if row["repeat"]:
        return "uncertain", "repeated_text"
    return "uncertain", "weak_evidence"


def align_pair(left, right, vectors, windows=None):
    slots = {}
    for current, targets, lang in (
        (left, right, right[0]["lang"]),
        (right, left, left[0]["lang"]),
    ):
        for row in current:
            slots[row["passage_id"], lang] = _default(row, targets)
    a = np.stack([vectors[r["passage_id"]] for r in left])
    b = np.stack([vectors[r["passage_id"]] for r in right])
    signals = [] if windows is not None else None
    edges = evidence(left, right, a @ b.T, signals)
    for e in edges.values():
        if e.seed:
            slots[left[e.x]["passage_id"], right[0]["lang"]] = (
                "uncertain",
                "sequence_conflict",
            )
            slots[right[e.y]["passage_id"], left[0]["lang"]] = (
                "uncertain",
                "sequence_conflict",
            )
    links = []
    path = chain(blocks(edges), len(left), len(right))
    if windows is not None:
        from .parallel_windows import extend

        path = extend(path, left, right, a, b, signals, windows)
    for block in path:
        members = [
            s["passage_id"]
            for s in left[block.x : block.x + block.n]
            + right[block.y : block.y + block.m]
        ]
        bid = _id("b", sorted(members))
        for e in block.edges:
            for src, dst, n, m, margin, reverse in (
                (left[e.x], right[e.y], block.n, block.m, e.forward, e.reverse),
                (right[e.y], left[e.x], block.m, block.n, e.reverse, e.forward),
            ):
                relation = (
                    "1:1"
                    if n == m == 1
                    else "1:N"
                    if n == 1
                    else "N:1"
                    if m == 1
                    else "N:M"
                )
                pid = src["passage_id"]
                slots[pid, dst["lang"]] = (
                    ("proposed", "direct_anchor")
                    if relation == "1:1"
                    else (
                        "partial",
                        "anchored_window"
                        if windows is not None and bid in windows
                        else "boundary_group",
                    )
                )
                links.append(
                    (
                        pid,
                        dst["passage_id"],
                        dst["lang"],
                        e.similarity / SCALE,
                        margin / SCALE,
                        reverse / SCALE,
                        e.neighbors / 2,
                        relation,
                        bid,
                    )
                )
    return slots, links


def align(rows, vectors, *, duplicates=None, windows=None):
    """Compare language pairs inside each work. Components serve navigation only."""
    works = defaultdict(lambda: defaultdict(list))
    slots = {}
    for row in rows:
        if duplicates and row["passage_id"] in duplicates:
            for target in LANGUAGES:
                if row["lang"] != target:
                    slots[row["passage_id"], target] = (
                        ("uncertain", "layout_duplicate")
                        if row["eligible"]
                        else ("withheld", "source_script")
                    )
        else:
            works[row["work_id"]][row["lang"]].append(row)
    links = []
    for work in sorted(works):
        editions = works[work]
        for r in editions.values():
            r.sort(key=lambda x: (x["start_offset"], x["passage_id"]))
            counts = Counter(_key(x["text"]) for x in r)
            for x in r:
                x["repeat"] = counts[_key(x["text"])] > 1
        for a, b in combinations(LANGUAGES, 2):
            if not editions[a] or not editions[b]:
                for lang, other in ((a, b), (b, a)):
                    for row in editions[lang]:
                        slots[row["passage_id"], other] = _default(row, [])
                continue
            pair, edges = align_pair(editions[a], editions[b], vectors, windows)
            slots.update(pair)
            links.extend(edges)
    return slots, links, components((r["passage_id"] for r in rows), links)


def components(identifiers, links):
    parent = {pid: pid for pid in identifiers}

    def find(s):
        while parent[s] != s:
            parent[s] = parent[parent[s]]
            s = parent[s]
        return s

    for a, b, *_ in links:
        x, y = find(a), find(b)
        parent[max(x, y)] = min(x, y)
    members = defaultdict(list)
    for pid in sorted(parent):
        members[find(pid)].append(pid)
    groups = {
        pid: _id("g", component) for component in members.values() for pid in component
    }
    return groups


def _stamped(path):
    _check(path.resolve() == path and path.is_file())
    s = path.stat()
    return (s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


@lru_cache(maxsize=4096)
def _digest(path, stamp):
    with path.open("rb") as stream:
        value = file_digest(stream, "sha256").hexdigest()
    _check(_stamped(path) == stamp)
    return value


def _hash(path):
    return _digest(path, _stamped(path))


def _root(home):
    return home_dir() if home is None else Path(home).expanduser().absolute()


def _index(home):
    return home / "index/study_partner"


def _inputs(home):
    index = _index(home)
    _check(_hash(DATA / "philosophy/works.json") == REGISTRY_SHA256)
    check_vector_model(index)
    paths = [index / "manifest.json", index / "corpus.duckdb"]
    paths += sorted((index / "batches").glob("*.npz"))
    registry = json.loads((DATA / "philosophy/works.json").read_bytes())["works"]
    refs = [
        (r["work_id"], lang)
        for r in registry
        for lang, meta in r["languages"].items()
        if lang in LANGUAGES
        and meta["status"] == "included"
        and not meta.get("derived")
    ]
    source = [
        DATA / f"{kind}/philosophy/{w}.{l1}.{ext}"
        for w, l1 in sorted(refs)
        for kind, ext in (("markdown", "md"), ("chunks", "json"))
    ]
    values = [(str(path.relative_to(index)), _hash(path)) for path in paths]
    values.extend((str(path.relative_to(DATA)), _hash(path)) for path in source)
    return sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def _load(home):
    index = _index(home)
    with database(index) as db:
        stored = {r[0]: r for r in db.execute("SELECT * FROM passages").fetchall()}
    rows = []
    for record in study_rows(DATA):
        _check(stored.pop(record[0], None) == record, "Study row or provenance changed")
        row = dict(zip(COLUMNS, record, strict=True))
        row["eligible"] = simplified(row["text"])
        if row["title"] and not simplified(row["title"]):
            row["title"] = None
        _check(simplified(row["edition"]))
        rows.append(row)
    manifest = json.loads((index / "manifest.json").read_bytes())
    _check(
        not stored
        and len(rows) == manifest["count"]
        and manifest["collection"] == "study_partner"
    )
    vectors = {}
    for file in sorted((index / "batches").glob("*.npz")):
        with np.load(file, allow_pickle=False) as bundle:
            keys = bundle["ids"].tolist()
            vecs = np.asarray(bundle["vectors"], dtype=np.float64)
            _check(vecs.shape == (len(keys), DIM) and np.isfinite(vecs).all())
            norms = np.linalg.norm(vecs, axis=1)
            _check(
                np.max(np.abs(norms - 1)) < 0.01
                and len(set(keys)) == len(keys)
                and not set(keys) & vectors.keys()
            )
            vectors.update(zip(keys, vecs / norms[:, None], strict=True))
    _check({r["passage_id"] for r in rows} == vectors.keys())
    return rows, vectors


SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE passages(passage_id TEXT PRIMARY KEY,work_id TEXT,lang TEXT,edition TEXT,chapter_id TEXT,
    source_sha256 TEXT,start_offset INTEGER,end_offset INTEGER,eligible INTEGER,group_id TEXT,title TEXT) WITHOUT ROWID;
CREATE TABLE slots(passage_id TEXT REFERENCES passages,target_lang TEXT,status TEXT,reason TEXT,
    certified INTEGER CHECK(certified=0),PRIMARY KEY(passage_id,target_lang)) WITHOUT ROWID;
CREATE TABLE edges(passage_id TEXT REFERENCES passages,target_id TEXT REFERENCES passages,target_lang TEXT,
    cosine REAL,margin REAL,reverse_margin REAL,neighbor_score REAL,relation TEXT,block_id TEXT,
    PRIMARY KEY(passage_id,target_id),FOREIGN KEY(passage_id,target_lang) REFERENCES slots) WITHOUT ROWID;
CREATE INDEX work_order ON passages(work_id,lang,start_offset);
CREATE INDEX by_group ON passages(group_id);
CREATE INDEX by_block ON edges(block_id);
"""


def _write(
    path,
    stamp,
    rows,
    slots,
    links,
    groups,
    *,
    variant="baseline",
    duplicates=None,
    windows=None,
):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        meta = dict(
            version=VERSION,
            registry=REGISTRY_SHA256,
            inputs=stamp,
            revision=REVISION,
            passages=str(len(rows)),
            slots=str(len(slots)),
            edges=str(len(links)),
        )
        if variant != "baseline":
            meta["variant"] = variant
            db.execute(
                "create table duplicates(passage_id TEXT PRIMARY KEY REFERENCES passages,canonical_id TEXT REFERENCES passages,distance INTEGER,run_chars INTEGER,lines INTEGER) without rowid"
            )
            db.execute(
                "create table windows(block_id TEXT PRIMARY KEY,pooled_cosine REAL,margin REAL,reverse_margin REAL,left_block TEXT,right_block TEXT) without rowid"
            )
        db.executemany("insert into meta values (?,?)", sorted(meta.items()))
        db.executemany(
            "insert into passages values (?,?,?,?,?,?,?,?,?,?,?)",
            sorted(
                (
                    r["passage_id"],
                    r["work_id"],
                    r["lang"],
                    r["edition"],
                    r["chapter_id"],
                    r["source_sha256"],
                    r["start_offset"],
                    r["end_offset"],
                    int(r["eligible"]),
                    groups[r["passage_id"]],
                    r.get("title"),
                )
                for r in rows
            ),
        )
        db.executemany(
            "insert into slots values (?,?,?,?,0)",
            sorted((*k, *v) for k, v in slots.items()),
        )
        db.executemany("insert into edges values (?,?,?,?,?,?,?,?,?)", sorted(links))
        if duplicates:
            db.executemany(
                "insert into duplicates values(?,?,?,?,?)",
                sorted((k, *v) for k, v in duplicates.items()),
            )
        if windows:
            db.executemany(
                "insert into windows values(?,?,?,?,?,?)",
                sorted((k, *v) for k, v in windows.items()),
            )
        _check(len(slots) == 2 * len(rows) and len(groups) == len(rows))
        _check(not db.execute("pragma foreign_key_check").fetchall())
        _check(db.execute("pragma integrity_check").fetchone() == ("ok",))


def _publish(stage, destination):
    if not destination.exists():
        stage.chmod(0o400)
        os.link(stage, destination)
    _check(
        _hash(stage) == _hash(destination),
        "Existing alignment snapshot differs. Keep the prior snapshot and review drift.",
    )


VARIANTS = ("baseline", "layout", "windows", "combined")


def _location(home, variant):
    _check(variant in VARIANTS)
    return home / "alignment" / ("" if variant == "baseline" else variant)


def build(*, home=None, variant="baseline"):
    home = _root(home)
    location = _location(home, variant)
    _check(location.resolve() == location)
    location.mkdir(mode=0o700, exist_ok=True, parents=True)
    _check(
        location.stat().st_uid == os.getuid() and location.stat().st_mode & 0o077 == 0,
        "Alignment folder must be private",
    )
    stamp = _inputs(home)
    rows, vec = _load(home)
    duplicates = None
    if variant in ("layout", "combined"):
        from .parallel_windows import layout_exclusions, FOUR_UP

        doc = (
            (DATA / "markdown/philosophy/zhuan-falun.zh-Hans.md").read_bytes().decode()
        )
        duplicates = layout_exclusions(
            [r for r in rows if r["source_sha256"] == FOUR_UP], doc
        )
    windows = {} if variant in ("windows", "combined") else None
    slots, links, groups = align(rows, vec, duplicates=duplicates, windows=windows)
    with tempfile.TemporaryDirectory(dir=location) as stage:
        path = Path(stage) / "parallel.sqlite"
        _write(
            path,
            stamp,
            rows,
            slots,
            links,
            groups,
            variant=variant,
            duplicates=duplicates,
            windows=windows,
        )
        digest = _hash(path)
        checksum = Path(stage) / "parallel.sha256"
        checksum.write_text(digest + "\n")
        _check(stamp == _inputs(home), "Study sources changed while building")
        if (location / checksum.name).exists():
            _check(_hash(checksum) == _hash(location / checksum.name))
        _publish(path, location / path.name)
        _publish(checksum, location / checksum.name)
    return dict(
        sha256=digest,
        variant=variant,
        duplicates=len(duplicates or {}),
        windows=len(windows or {}),
        passages=len(rows),
        slots=len(slots),
        statuses=Counter(t[0] for t in slots.values()),
        reasons=Counter(t[1] for t in slots.values()),
        directed_edges=len(links),
        groups=len(set(groups.values())),
        blocks=Counter(
            "1:N" if x[7] == "N:1" else x[7] for x in {s[8]: s for s in links}.values()
        ),
    )


def _open(home, variant):
    location = _location(home, variant)
    dbfile = location / "parallel.sqlite"
    checksum = location / "parallel.sha256"
    for p in (location, dbfile, checksum):
        _check(
            p.resolve() == p
            and p.exists()
            and p.stat().st_uid == os.getuid()
            and p.stat().st_mode & 0o077 == 0
        )
    _check(_hash(dbfile) + "\n" == checksum.read_text())
    conn = sqlite3.connect(dbfile.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        conn.execute("pragma trusted_schema=OFF")
        conn.execute("pragma query_only=ON")
        meta = dict(conn.execute("select key,value from meta"))
        _check(
            meta["version"] == VERSION
            and meta.get("variant", "baseline") == variant
            and meta["inputs"] == _inputs(home)
            and meta["registry"] == REGISTRY_SHA256
            and meta["revision"] == REVISION
        )
        conn.row_factory = sqlite3.Row
        return conn
    except BaseException:
        conn.close()
        raise


@lru_cache(maxsize=256)
def _document(path, digest, stamp):
    raw = path.read_bytes()
    _check(sha256(raw).hexdigest() == digest and _stamped(path) == stamp)
    return raw.decode()


def _span(row, documents):
    out = dict(row)
    wid, lang = out["work_id"], out["lang"]
    _check(re.fullmatch("[a-z0-9_-]+", wid) and lang in LANGUAGES)
    key = wid, lang, out["source_sha256"]
    if key not in documents:
        path = DATA / f"markdown/philosophy/{wid}.{lang}.md"
        documents[key] = _document(path, key[2], _stamped(path))
    doc = documents[key]
    start, end = out["start_offset"], out["end_offset"]
    _check(0 <= start < end <= len(doc))
    out["eligible"] = bool(out["eligible"])
    out["text"] = doc[start:end] if out["eligible"] else None
    out["collection"] = "study_partner"
    return out


# A release is an explicit, digest-bound decision. No automatic fallback to a
# research snapshot when the independent rejection list changes or disappears.
SELECTED = "combined"
SELECTED_SHA = "ea095345434f477cc17ff6d41607ad191691358dd2cd38239acfa4eb2e148850"
QUARANTINE_SHA = "6c1d748811eb7c5e82186615d631e442c9e0d17d2665e2830f57edf31aa22c87"


def exclusion_set(conn, pairs, variant):
    affected = set()
    _check(type(pairs) is list)
    found = set()
    for pair in pairs:
        _check(
            type(pair) is list
            and len(pair) == 2
            and all(type(k) is str and k for k in pair)
        )
        key = tuple(sorted(pair))
        _check(key not in found)
        found.add(key)
        row = conn.execute(
            "select block_id from edges where passage_id=? and target_id=?", pair
        ).fetchone()
        _check(row is not None, "Unknown rejected edge")
        affected.add(row[0])
    if variant != "baseline":
        # Extensions must retain both original flanking anchors.
        for block, left, right in conn.execute(
            "select block_id,left_block,right_block from windows"
        ):
            if left in affected or right in affected:
                affected.add(block)
    return affected


def release_filter(home, variant, conn):
    _check(
        variant == SELECTED
        and _hash(_location(home, variant) / "parallel.sqlite") == SELECTED_SHA
    )
    path = home / "alignment/audit/quarantine.json"
    _check(
        path.is_file()
        and _hash(path) == QUARANTINE_SHA
        and path.stat().st_uid == os.getuid()
        and path.stat().st_mode & 0o077 == 0,
        "Verified release quarantine required",
    )
    raw = path.read_bytes()
    _check(sha256(raw).hexdigest() == QUARANTINE_SHA)
    data = json.loads(raw)
    _check(data["snapshot_sha256"] == SELECTED_SHA)
    rejected = exclusion_set(conn, data["pairs"], variant)
    rows = conn.execute("select passage_id from passages")
    groups = components(
        (r[0] for r in rows),
        (
            (s, t)
            for s, t, b in conn.execute(
                "select passage_id,target_id,block_id from edges"
            )
            if b not in rejected
        ),
    )
    return rejected, groups


def _records(home, passage_id, variant, release):
    _check(type(release) is bool)
    if variant is None:
        variant = SELECTED
    try:
        with closing(_open(home, variant)) as conn:
            rejected, groups = (
                release_filter(home, variant, conn) if release else (set(), {})
            )
            pooled = (
                {}
                if variant == "baseline"
                else {
                    r["block_id"]: dict(r)
                    for r in conn.execute("select * from windows")
                }
            )
            if passage_id is None:
                source_query = "select * from passages order by work_id,lang,start_offset,passage_id"
                passages = list(conn.execute(source_query))
                roots = passages
                slots = conn.execute(
                    "select * from slots order by passage_id,target_lang"
                ).fetchall()
                links = conn.execute(
                    "select * from edges order by passage_id,target_id"
                ).fetchall()
            else:
                roots = conn.execute(
                    "select * from passages where passage_id=?", (passage_id,)
                ).fetchall()
                if not roots:
                    return
                passages = (
                    roots
                    + conn.execute(
                        "select p.* from passages p join edges e on p.passage_id=e.target_id where e.passage_id=?",
                        (passage_id,),
                    ).fetchall()
                )
                slots = conn.execute(
                    "select * from slots where passage_id=? order by target_lang",
                    (passage_id,),
                ).fetchall()
                links = conn.execute(
                    "select * from edges where passage_id=?", (passage_id,)
                ).fetchall()
        documents = {}
        spans = {r["passage_id"]: _span(r, documents) for r in passages}
        if release:
            for pid, span in spans.items():
                span["group_id"] = groups[pid]
        states = defaultdict(dict)
        targets = defaultdict(list)
        for r in slots:
            _check(r["certified"] == 0)
            states[r["passage_id"]][r["target_lang"]] = (r["status"], r["reason"])
        for edge in links:
            bid = edge["block_id"]
            if bid in rejected:
                states[edge["passage_id"]][edge["target_lang"]] = (
                    "withheld",
                    "semantic_conflict",
                )
                continue
            item = dict(edge)
            if bid in pooled:
                window = dict(pooled[bid])
                if LANGUAGES.index(spans[edge["passage_id"]]["lang"]) > LANGUAGES.index(
                    edge["target_lang"]
                ):
                    window["margin"], window["reverse_margin"] = (
                        window["reverse_margin"],
                        window["margin"],
                    )
                item["window"] = window
            targets[edge["passage_id"], edge["target_lang"]].append(item)
        for row in roots:
            pid = row["passage_id"]
            result = {}
            for lang, (status, reason) in states[pid].items():
                proof = sorted(
                    targets[pid, lang],
                    key=lambda e: spans[e["target_id"]]["start_offset"],
                )
                matches = [dict(spans[x["target_id"]]) for x in proof]
                _check(bool(matches) == (status in ("proposed", "partial")))
                _check(
                    all(
                        row["eligible"]
                        and s["eligible"]
                        and s["work_id"] == row["work_id"]
                        and s["lang"] == lang
                        for s in matches
                    )
                )
                result[lang] = dict(
                    status=status,
                    reason=reason,
                    certified=False,
                    targets=matches,
                    evidence=proof,
                )
            _check(set(result) == set(LANGUAGES) - {row["lang"]})
            yield dict(
                source=dict(spans[pid]), group_id=spans[pid]["group_id"], slots=result
            )
    except (OSError, sqlite3.Error, UnicodeError, KeyError) as exc:
        raise ValueError("Missing, stale or invalid alignment inputs") from exc


def lookup(passage_id, *, home=None, variant=None, release=True):
    """Return a single source and its two direct language slots. Missing IDs yield None."""
    _check(isinstance(passage_id, str) and passage_id)
    return next(_records(_root(home), passage_id, variant, release), None)


def iter_records(*, home=None, variant=None, release=True):
    """Load one checked snapshot ordered by work, language and source offset."""
    yield from _records(_root(home), None, variant, release)


def _offline(event, args):
    if event in {
        "socket.connect",
        "socket.sendto",
        "socket.getaddrinfo",
        "socket.gethostbyname",
    }:
        raise RuntimeError("Offline only")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=VARIANTS, default=SELECTED)
    parser.add_argument(
        "--research",
        action="store_true",
        help="Explicitly access unfiltered research snapshots",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="Verify and count stored rows (default)"
    )
    mode.add_argument("--lookup", metavar="PASSAGE_ID")
    mode.add_argument(
        "--build",
        action="store_true",
        help="Recompute one research snapshot and compare existing bytes",
    )
    args = parser.parse_args()
    if args.build and not args.research:
        parser.error("Use --research to build raw research snapshots")
    if not args.research and args.variant != SELECTED:
        parser.error("Only the selected release is available without --research")
    sys.addaudithook(_offline)
    os.umask(0o077)
    options = dict(variant=args.variant, release=not args.research)
    if args.build:
        report = build(variant=args.variant)
    elif args.lookup:
        report = lookup(args.lookup, **options)
    else:
        statuses = Counter()
        rows = 0
        for item in iter_records(**options):
            rows += 1
            statuses.update(x["status"] for x in item["slots"].values())
        report = dict(
            variant=args.variant,
            release=not args.research,
            passages=rows,
            statuses=statuses,
        )
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
