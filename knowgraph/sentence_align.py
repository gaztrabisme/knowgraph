"""Offline bilingual source-backed sentence overlap. Never certifies a translation."""

import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import monotonic

import numpy as np

from . import (
    parallel_corpus as pc,
    sentence_align_units as su,
    sentence_align_match as sm,
)
from .edition_recovery import DIGEST as RECOVERY
from .parallel_corpus import _check

VERSION = "sentence-1"
SNAPSHOT = "6a10155bd14872b2f550c286b3ce319be10c4d4a40cd2956029c95a5ce55e3fe"
QUARANTINE = "515396e1c54f091595a93af78ab4ab69591219370575d433e98ac4ce82cdeaca"

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE passages(passage_id TEXT PRIMARY KEY,work_id TEXT,lang TEXT,edition TEXT,
    chapter_id TEXT,source_sha256 TEXT,start_offset INTEGER,end_offset INTEGER,
    eligible INTEGER,title TEXT) WITHOUT ROWID;
CREATE TABLE units(unit_id TEXT PRIMARY KEY,work_id TEXT,lang TEXT,edition TEXT,
    chapter_id TEXT,source_sha256 TEXT,start_offset INTEGER,end_offset INTEGER,
    kind TEXT,duplicate INTEGER) WITHOUT ROWID;
CREATE TABLE membership(passage_id TEXT REFERENCES passages,unit_id TEXT REFERENCES units,
    start_offset INTEGER,end_offset INTEGER,PRIMARY KEY(passage_id,unit_id)) WITHOUT ROWID;
CREATE TABLE slots(unit_id TEXT REFERENCES units,target_lang TEXT,status TEXT,reason TEXT,
    certified INTEGER CHECK(certified=0),PRIMARY KEY(unit_id,target_lang)) WITHOUT ROWID;
CREATE TABLE edges(unit_id TEXT REFERENCES units,target_id TEXT REFERENCES units,target_lang TEXT,
    cosine REAL,margin REAL,reverse_margin REAL,neighbor_score REAL,relation TEXT,block_id TEXT,
    PRIMARY KEY(unit_id,target_id),FOREIGN KEY(unit_id,target_lang) REFERENCES slots) WITHOUT ROWID;
CREATE TABLE windows(block_id TEXT PRIMARY KEY,pooled_cosine REAL,margin REAL,reverse_margin REAL,left_block TEXT,right_block TEXT) WITHOUT ROWID;
CREATE TABLE comparisons(work_id TEXT,lang TEXT,chapter_id TEXT,standalone_id TEXT,
    publication_id TEXT,event_date TEXT,PRIMARY KEY(work_id,lang,chapter_id)) WITHOUT ROWID;
CREATE INDEX passage_order ON passages(work_id,lang,start_offset);
CREATE INDEX unit_order ON units(work_id,lang,start_offset);
CREATE INDEX members ON membership(unit_id);
CREATE INDEX by_block ON edges(block_id);
"""


def _private(path):
    _check(
        path.is_file()
        and path.resolve() == path
        and path.stat().st_uid == os.getuid()
        and not path.stat().st_mode & 0o077
    )
    return path


def _metadata(home):
    _check(
        pc._hash(_private(home / "alignment/combined/parallel.sqlite"))
        == pc.SELECTED_SHA
    )
    _check(
        pc._hash(_private(home / "alignment/audit/quarantine.json"))
        == pc.QUARANTINE_SHA
    )
    _check(pc._hash(sm.STAGED_FILE) == sm.STAGED)
    folder = home / "sentences/recovery"
    raw = _private(folder / "editions.json").read_bytes()
    _check(sha256(raw).hexdigest() == RECOVERY)
    docs = {}
    for row in json.loads(raw):
        if row["status"] != "available":
            continue
        path = _private(folder / row["source_path"])
        _check(path.parent == folder and pc._hash(path) == row["source_sha256"])
        docs[row["work_id"], row["lang"]] = row
    return dict(
        version=VERSION,
        inputs=pc._inputs(home),
        revision=pc.REVISION,
        registry=pc.REGISTRY_SHA256,
        baseline=pc.SELECTED_SHA,
        prior_quarantine=pc.QUARANTINE_SHA,
        staged=sm.STAGED,
        recovery=RECOVERY,
    ), docs


def _write(
    path, metadata, passages, units, membership, slots, edges, windows, counts, leads
):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("pragma foreign_keys=ON")
        db.execute("pragma cache_size=-160000")
        db.executescript(SCHEMA)
        meta = dict(
            metadata,
            passages=str(len(passages)),
            units=str(len(units)),
            membership=str(len(membership)),
            slots=str(len(slots)),
            edges=str(len(edges)),
            **{k: str(v) for k, v in counts.items()},
        )
        db.executemany("insert into meta values (?,?)", sorted(meta.items()))
        fields = (
            "work_id",
            "lang",
            "edition",
            "chapter_id",
            "source_sha256",
            "start_offset",
            "end_offset",
        )
        for table, key, rows, rest in [
            ("passages", "passage_id", passages, ("eligible", "title")),
            ("units", "unit_id", units, ("kind", "duplicate")),
        ]:
            names = (key,) + fields + rest
            db.executemany(
                f"insert into {table} values (?,?,?,?,?,?,?,?,?,?)",
                (
                    tuple(r[k] for k in names)
                    for r in sorted(rows, key=lambda x: x[key])
                ),
            )
        db.executemany("insert into membership values (?,?,?,?)", sorted(membership))
        db.executemany(
            "insert into slots values (?,?,?,?,0)",
            sorted((*k, *v) for k, v in slots.items()),
        )
        db.executemany("insert into edges values (?,?,?,?,?,?,?,?,?)", sorted(edges))
        db.executemany(
            "insert into windows values (?,?,?,?,?,?)",
            sorted((k, *v) for k, v in windows.items()),
        )
        db.executemany("insert into comparisons values (?,?,?,?,?,?)", sorted(leads))
        _check(len(slots) == 2 * len(units))
        _check(not db.execute("pragma foreign_key_check").fetchall())
        _check(db.execute("pragma integrity_check").fetchone() == ("ok",))


def build(*, home=None):
    root = pc._root(home)
    folder = su.directory(root / "sentences")
    meta, docs = _metadata(root)
    start = monotonic()
    passages, units, members = su.originals(root)
    _check(not {(p["work_id"], p["lang"]) for p in passages} & docs.keys())
    vectors = su.batches(root, units)
    extra, add, clips = su.recoveries(root)
    vectors.update(su.batches(root, add))
    passages.extend(extra)
    units.extend(add)
    members.extend(clips)
    _check(len(units) == len(vectors))
    fingerprint = sha256()
    for key in sorted(vectors):
        fingerprint.update(key.encode())
        fingerprint.update(vectors[key].astype("<f4", copy=False).tobytes())
        vectors[key] = np.asarray(vectors[key], dtype=np.float64)
    print(
        "inputs",
        len(passages),
        len(units),
        len(members),
        round(monotonic() - start, 2),
        flush=True,
    )
    withheld = {(p["work_id"], p["lang"]) for p in passages} - {
        (r["work_id"], r["lang"]) for r in units
    }
    output = sm.match(
        units,
        vectors,
        sm.prior_exclusions(root, members),
        aliases=None,
        withheld=withheld,
    )
    print("scoring", dict(output[3]), round(monotonic() - start, 2), flush=True)
    with TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp) / "alignment.sqlite"
        _write(
            stage,
            dict(meta, vectors=fingerprint.hexdigest()),
            passages,
            units,
            members,
            *output,
        )
        checksum = Path(temp) / "alignment.sha256"
        checksum.write_text(pc._hash(stage) + "\n")
        _check(meta == _metadata(root)[0])
        if SNAPSHOT:
            _check(pc._hash(stage) == SNAPSHOT)
        pc._publish(stage, folder / stage.name)
        pc._publish(checksum, folder / checksum.name)
        return dict(snapshot=pc._hash(stage), elapsed=round(monotonic() - start, 2))


def quarantine(db, pairs):
    _check(type(pairs) is list)
    affected = set()
    seen = set()
    for p in pairs:
        _check(type(p) is list and len(p) == 2 and all(type(k) is str and k for k in p))
        key = tuple(sorted(p))
        _check(key not in seen)
        seen.add(key)
        block = db.execute(
            "select block_id from edges where unit_id=? and target_id=?", p
        ).fetchone()
        _check(block is not None, "Unknown rejected sentence pair")
        affected.add(block[0])
    pending = db.execute("select block_id,left_block,right_block from windows")
    return affected | {
        block for block, left, right in pending if left in affected or right in affected
    }


def _open(root, release):
    _check(type(release) is bool)
    folder = root / "sentences"
    path = _private(folder / "alignment.sqlite")
    checksum = pc._hash(path)
    _check(_private(folder / "alignment.sha256").read_text() == checksum + "\n")
    meta, recovered = _metadata(root)
    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        db.execute("pragma trusted_schema=OFF")
        db.execute("pragma query_only=ON")
        db.execute("pragma cache_size=-120000")
        db.row_factory = sqlite3.Row
        observed = dict(db.execute("select key,value from meta"))
        _check(meta.items() <= observed.items())
        blocked = set()
        if release:
            _check(checksum == SNAPSHOT, "Verified sentence release required")
            raw = _private(folder / "audit/quarantine.json").read_bytes()
            _check(sha256(raw).hexdigest() == QUARANTINE)
            q = json.loads(raw)
            _check(q["snapshot_sha256"] == SNAPSHOT)
            blocked = quarantine(db, q["pairs"])
        return db, recovered, blocked
    except BaseException:
        db.close()
        raise


def _read(root, db, recovered, blocked, *, pid=None, unit_only=False):
    docs = {}
    windows = {r["block_id"]: dict(r) for r in db.execute("select * from windows")}
    leads = {
        (r["work_id"], r["lang"], r["chapter_id"], r["standalone_id"]): dict(r)
        for r in db.execute("select * from comparisons")
    }

    def span(row):
        s = dict(row)
        w, lang, digest = s["work_id"], s["lang"], s["source_sha256"]
        edition = recovered.get((w, lang))
        if edition:
            _check(
                (digest, s["edition"], s["chapter_id"])
                == (edition["source_sha256"], edition["edition"], edition["chapter_id"])
            )
            path = root / "sentences/recovery" / edition["source_path"]
            s.update(
                recovered=True,
                url=edition["url"],
                provenance=edition["provenance"],
                collection="sentence_recovery",
            )
        else:
            _check(re.fullmatch("[a-z0-9_-]+", w) and lang in pc.LANGUAGES)
            path = pc.DATA / f"markdown/philosophy/{w}.{lang}.md"
            s.update(
                recovered=False, url=None, provenance=None, collection="study_partner"
            )
        key = w, lang, digest
        if key not in docs:
            docs[key] = pc._document(path, digest, pc._stamped(path))
        doc = docs[key]
        a, b = s["start_offset"], s["end_offset"]
        _check(0 <= a < b <= len(doc))
        if "passage_id" in s:
            s.update(eligible=bool(s["eligible"]), group_id=None)
        else:
            s["duplicate"] = bool(s["duplicate"])
        s["text"] = doc[a:b] if s.get("eligible", True) else None
        return s

    @lru_cache(4096)
    def unit(uid):
        return span(
            db.execute("select * from units where unit_id=?", (uid,)).fetchone()
        )

    def entry(uid, small=False):
        result = {}
        for row in db.execute(
            "select * from slots where unit_id=? order by target_lang", (uid,)
        ):
            lang = row["target_lang"]
            result[lang] = dict(
                status=row["status"],
                reason=row["reason"],
                certified=False,
                cross_work=row["reason"] == "cross_work_overlap",
                targets=[],
                evidence=[],
            )
        if small:
            for item in result.values():
                item.update(status="withheld", reason="small_clip", cross_work=False)
        else:
            edges = list(db.execute("select * from edges where unit_id=?", (uid,)))
            for e in sorted(edges, key=lambda r: unit(r["target_id"])["start_offset"]):
                item = result[e["target_lang"]]
                if e["block_id"] in blocked:
                    item.update(
                        status="withheld", reason="independent_review", cross_work=False
                    )
                    continue
                target = unit(e["target_id"]).copy()
                source = unit(uid)
                _check(
                    target["lang"] == e["target_lang"]
                    and (source["work_id"] != target["work_id"]) == item["cross_work"]
                )
                proof = dict(e)
                if item["cross_work"]:
                    chapter, standalone = (
                        (source, target) if target["lang"] == "vi" else (target, source)
                    )
                    proof["comparison"] = leads[
                        chapter["work_id"],
                        chapter["lang"],
                        chapter["chapter_id"],
                        standalone["work_id"],
                    ].copy()
                if e["block_id"] in windows:
                    window = windows[e["block_id"]].copy()
                    if pc.LANGUAGES.index(source["lang"]) > pc.LANGUAGES.index(
                        target["lang"]
                    ):
                        window["margin"], window["reverse_margin"] = (
                            window["reverse_margin"],
                            window["margin"],
                        )
                    proof["window"] = window
                item["targets"].append(target)
                item["evidence"].append(proof)
        _check(set(result) == set(pc.LANGUAGES) - {unit(uid)["lang"]})
        _check(
            all(
                bool(slot["targets"]) == (slot["status"] in ("proposed", "partial"))
                for slot in result.values()
            )
        )
        return dict(source=unit(uid).copy(), slots=result)

    if unit_only:
        units = (
            db.execute(
                "select unit_id from units order by work_id,lang,start_offset,unit_id"
            )
            if pid is None
            else db.execute("select unit_id from units where unit_id=?", (pid,))
        )
        for (uid,) in units:
            yield entry(uid)
        return
    records = (
        db.execute(
            "select * from passages order by work_id,lang,start_offset,passage_id"
        )
        if pid is None
        else db.execute("select * from passages where passage_id=?", (pid,))
    )
    for row in records:
        source = span(row)
        entries = []
        for uid, a, b in db.execute(
            "select unit_id,start_offset,end_offset from membership where passage_id=? order by start_offset,unit_id",
            (source["passage_id"],),
        ):
            u = unit(uid)
            x = a - u["start_offset"]
            y = b - u["start_offset"]
            _check(0 <= x < y <= len(u["text"]))
            item = entry(uid, sm.clipped(u["text"], x, y))
            fragment = u["text"][x:y]
            _check(
                fragment
                == source["text"][
                    a - source["start_offset"] : b - source["start_offset"]
                ]
            )
            item.update(
                clip_start=a,
                clip_end=b,
                clip_text=fragment,
                clip_fraction=1.0
                if x == 0 and y == len(u["text"])
                else len("".join(fragment.split())) / len("".join(u["text"].split())),
            )
            entries.append(item)
        _check(bool(entries) == source["eligible"])
        yield dict(source=source, units=entries)


def _stream(home, release, **options):
    root = pc._root(home)
    db, recovered, blocked = _open(root, release)
    with closing(db):
        yield from _read(root, db, recovered, blocked, **options)


def lookup(passage_id, *, home=None, release=True):
    """Exact passage intersections, with unsafe tiny projections suppressed."""
    _check(type(passage_id) is str and passage_id)
    with closing(_stream(home, release, pid=passage_id)) as rows:
        return next(rows, None)


def lookup_unit(unit_id, *, home=None, release=True):
    """Explicitly select a whole source sentence or line."""
    _check(type(unit_id) is str and unit_id)
    with closing(_stream(home, release, pid=unit_id, unit_only=True)) as rows:
        return next(rows, None)


def iter_records(*, home=None, release=True):
    return _stream(home, release)


def iter_units(*, home=None, release=True):
    return _stream(home, release, unit_only=True)


def check(*, home=None, release=True):
    root = pc._root(home)
    db, _, blocked = _open(root, release)
    with closing(db):
        _check(db.execute("pragma integrity_check").fetchone()[0] == "ok")
        counts = Counter(r[0] for r in db.execute("select status from slots"))
        stats = dict(db.execute("select key,value from meta"))
        removed = Counter()
        for block in blocked:
            for uid, lang in db.execute(
                "select unit_id,target_lang from edges where block_id=?", (block,)
            ):
                removed[uid, lang] += 1
        adjusted = Counter()
        for key, number in removed.items():
            status, reason = db.execute(
                "select status,reason from slots where unit_id=? and target_lang=?", key
            ).fetchone()
            adjusted["edges"] += number
            if reason == "cross_work_overlap":
                adjusted["cross_edges"] += number
            else:
                adjusted["same_slots"] += 1
                adjusted["same_edges"] += number
            counts[status] -= 1
            counts["withheld"] += 1
        for name, number in adjusted.items():
            stats["pre_review_" + name] = stats[name]
            stats[name] = str(int(stats[name]) - number)
        return dict(
            stats,
            status=dict(counts),
            linked_slots=counts["proposed"] + counts["partial"],
            blocked_blocks=len(blocked),
            blocked_slots=len(removed),
            release=release,
        )


def coverage(*, home=None, release=True):
    """Comparable passage projection. Every original request is counted once."""
    root = pc._root(home)
    baseline = {
        (r["source"]["passage_id"], lang)
        for r in pc.iter_records(home=root)
        for lang, slot in r["slots"].items()
        if slot["targets"]
    }
    counts = Counter()
    by_lang = {}
    for row in iter_records(home=root, release=release):
        src = row["source"]
        if src["recovered"]:
            continue
        for lang in pc.LANGUAGES:
            if lang == src["lang"]:
                continue
            old = (src["passage_id"], lang) in baseline
            hits = [
                u["slots"][lang] for u in row["units"] if u["slots"][lang]["targets"]
            ]
            scopes = {
                "cross_work"
                if item["cross_work"]
                else "recovered"
                if item["targets"][0]["recovered"]
                else "same_original"
                for item in hits
            }
            _check(len(scopes) <= 1)
            for result in (
                counts,
                by_lang.setdefault(src["lang"] + "→" + lang, Counter()),
            ):
                result["slots"] += 1
                result["baseline"] += int(old)
                result["sentence"] += int(bool(hits))
                result["both"] += int(old and bool(hits))
                result["new_only"] += int(not old and bool(hits))
                result["old_only"] += int(old and not hits)
                result.update(scopes)
    _check(counts["baseline"] == len(baseline))
    return dict(totals=counts, by_direction=by_lang, release=release)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--build", action="store_true")
    action.add_argument("--check", action="store_true")
    action.add_argument("--coverage", action="store_true")
    action.add_argument("--lookup")
    action.add_argument("--unit")
    parser.add_argument(
        "--research", action="store_true", help="Explicitly inspect pre-review evidence"
    )
    args = parser.parse_args()
    os.umask(0o077)
    sys.addaudithook(pc._offline)
    if args.build:
        result = build()
    elif args.coverage:
        result = coverage(release=not args.research)
    elif args.check:
        result = check(release=not args.research)
    elif args.lookup is not None:
        result = lookup(args.lookup, release=not args.research)
    else:
        result = lookup_unit(args.unit, release=not args.research)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
