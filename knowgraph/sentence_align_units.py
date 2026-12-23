"""Exact source intervals and resumable local sentence vectors."""

from collections import defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import os
import json
import re
import sys
from tempfile import TemporaryDirectory
from time import monotonic

import numpy as np

from . import parallel_corpus as pc, segment, store
from .parallel_corpus import _check

_END = re.compile(
    r"""(?:[!?。！？]+|…{2,}|\.+(?=[’”"'）)\]】』」]*?(?:\s|$)))[’”"'）)\]】』」]*"""
)
_ABBR = re.compile(
    r"(?:\b(?:Mr|Dr|Mrs|Ms|Prof|Sr|Jr|Mt|St|vs|etc|e\.g|i\.e)|\b[A-Z])\.$"
)
_KEYS = ("work_id", "lang", "edition", "chapter_id", "source_sha256")


def boundaries(text, *, verse=False, structure=None):
    """Do not split at hard wraps, decimals, or common English honorifics."""

    def trim(a, b, kind):
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a < b:
            yield a, b, kind

    def sentences(a, b, kind):
        if kind in ("heading", "verse"):
            yield from trim(a, b, kind)
            return
        for m in _END.finditer(text, a, b):
            if m.group() == "." and _ABBR.search(text[max(a, m.start() - 8) : m.end()]):
                continue
            # Long damaged extracts are bounded on a clause or word if possible.
            for u, v in segment._cut(text, a, m.end(), 700):
                yield from trim(u, v, kind)
            a = m.end()
        for u, v in segment._cut(text, a, b, 700):
            yield from trim(u, v, kind)

    start = pos = 0
    previous = "prose"
    lines = text.splitlines(keepends=True)
    for i, raw in enumerate(lines):
        # Archived Markdown also breaks at superscript note numbers and
        # inline stage directions. Only the attested header/signature lines
        # and verse lines justify a break independent of punctuation.
        fixed = (
            structure in ("signed", "full_pdf") and (i == 0 or i >= len(lines) - 2)
        ) or (structure == "lecture" and i < 3)
        line = raw.strip()
        kind = (
            "blank"
            if not line
            else "heading"
            if fixed or (len(line) <= 160 and segment._HEADING.fullmatch(line))
            else "question"
            if segment._QUESTION.match(line)
            else "answer"
            if segment._ANSWER.match(line)
            else "verse"
            if verse
            else "prose"
        )
        if kind != "prose" or previous in ("heading", "verse", "blank"):
            yield from sentences(start, pos, previous)
            start = pos
            previous = kind
        pos += len(raw)
    yield from sentences(start, len(text), previous)


def intervals(rows, doc, duplicates):
    """Union overlapping input intervals and bridge whitespace in a single chapter."""
    start = end = last = None
    for r in rows:
        if not r["eligible"]:
            continue
        a, b = r["start_offset"], r["end_offset"]
        key = (r["chapter_id"], r["passage_id"] in duplicates)
        if end is None or key != last or (a > end and doc[end:a].strip()):
            if end is not None:
                yield start, end, last
            start, end, last = a, b, key
        else:
            end = max(end, b)
    if end is not None:
        yield start, end, last


def split_document(rows, doc, duplicates):
    rows = sorted(rows, key=lambda r: r["start_offset"])
    first = rows[0]
    _check(sha256(doc.encode()).hexdigest() == first["source_sha256"])
    units = []
    memberships = []
    cursor = 0
    for a, b, (chapter, duplicate) in intervals(rows, doc, duplicates):
        for lo, hi, kind in boundaries(
            doc[a:b],
            verse=first["work_id"].startswith("hong-yin")
            or first.get("provenance") == "anthology_alternative"
            or first.get("boundaries") == "meaning",
            structure=first.get("boundaries"),
        ):
            x, y = a + lo, a + hi
            uid = pc._id(
                "s",
                first["work_id"],
                first["lang"],
                first["edition"],
                first["source_sha256"],
                x,
                y,
            )
            u = dict((k, first[k]) for k in _KEYS)
            t = doc[x:y]
            _check(pc.simplified(t), "Script-unsafe sentence")
            u.update(
                unit_id=uid,
                start_offset=x,
                end_offset=y,
                kind=kind,
                text=t,
                chapter_id=chapter,
                duplicate=duplicate,
            )
            units.append(u)
            while cursor < len(rows) and rows[cursor]["end_offset"] <= x:
                cursor += 1
            for j in range(cursor, len(rows)):
                r = rows[j]
                if r["start_offset"] >= y:
                    break
                left, right = max(x, r["start_offset"]), min(y, r["end_offset"])
                if left < right and r["eligible"] and doc[left:right].strip():
                    memberships.append((r["passage_id"], uid, left, right))
    return units, memberships


def originals(home):
    by = defaultdict(list)
    units = []
    membership = []
    docs = {}
    with closing(pc._open(home, pc.SELECTED)) as conn:
        pc.release_filter(home, pc.SELECTED, conn)
        duplicates = dict(
            conn.execute("select passage_id,canonical_id from duplicates")
        )
        for r in conn.execute(
            "select * from passages order by work_id,lang,start_offset"
        ):
            row = pc._span(r, docs)
            by[row["work_id"], row["lang"], row["source_sha256"]].append(row)
    for key, rows in by.items():
        u, m = split_document(rows, docs[key], duplicates)
        units.extend(u)
        membership.extend(m)
    return [r for rows in by.values() for r in rows], units, membership


def recoveries(home):
    from .edition_recovery import DIGEST, checked, iter_editions

    manifest = json.loads(checked(home / "sentences/recovery/editions.json", DIGEST))
    structure = {
        r["source_sha256"]: r["evidence"]["boundaries"]
        for r in manifest
        if r["status"] == "available"
    }

    passages = []
    units = []
    membership = []
    for doc in iter_editions(home=home):
        _check(doc["lang"] == "vi" and pc.simplified(doc["edition"]))
        row = dict(
            doc,
            passage_id="temporary",
            boundaries=structure[doc["source_sha256"]],
            eligible=True,
            start_offset=0,
            end_offset=len(doc["text"]),
        )
        rows, _ = split_document([row], doc["text"], set())
        _check(rows)
        for u in rows:
            uid = u["unit_id"]
            passages.append(
                dict(
                    u,
                    passage_id=uid,
                    eligible=True,
                    title=None,
                    group_id=None,
                    collection="sentence_recovery",
                )
            )
            units.append(u)
            membership.append((uid, uid, u["start_offset"], u["end_offset"]))
    return passages, units, membership


def directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check(
        path.resolve() == path
        and path.stat().st_uid == os.getuid()
        and not path.stat().st_mode & 0o077
    )
    return path


def cache_key(text):
    return sha256(("Document\n" + store.REVISION + "\n" + text).encode()).hexdigest()


def batches(home, units, *, encode=False):
    """Stable length buckets, explicit per-shard ID sequence and pinned model."""
    directory(home / "sentences")
    folder = directory(home / "sentences/vectors")
    unique = {}
    ids = {}
    for u in units:
        text = " ".join(u["text"].split())
        _check(not any(m in text for m in ("<|image|>", "<|audio|>", "<|video|>")))
        key = cache_key(text)
        ids[u["unit_id"]] = key
        if key not in unique:
            length = len(text.split()) + len(re.findall(r"[\u3400-\u9fff]", text))
            unique[key] = (length, text)
    keys = sorted(unique, key=lambda k: (unique[k][0], k))
    vectors = {}
    start = monotonic()
    if encode:
        print("sentences,unique", len(units), len(keys), flush=True)
    for a in range(0, len(keys), 1024):
        subset = keys[a : a + 1024]
        dest = folder / (sha256("".join(subset).encode()).hexdigest() + ".npz")
        if not dest.exists():
            _check(encode, "Run sentence embedding stage first")
            batch_size = (
                128
                if unique[subset[-1]][0] <= 64
                else 64
                if unique[subset[-1]][0] <= 120
                else 32
            )
            results = store.encoder().encode(
                [unique[k][1] for k in subset],
                batch_size=batch_size,
                prompt_name="Document",
                normalize_embeddings=True,
                show_progress_bar=False,
                convert_to_numpy=True,
            )
            v = np.asarray(results, dtype=np.float32)
            norms = np.linalg.norm(v, axis=1, keepdims=True)
            _check(np.isfinite(norms).all() and np.max(np.abs(norms - 1)) < 0.1)
            with TemporaryDirectory(dir=folder) as temp:
                stage = Path(temp) / "batch.npz"
                np.savez(stage, ids=subset, vectors=v / norms)
                pc._publish(stage, dest)
        _check(
            dest.is_file() and not dest.is_symlink() and not dest.stat().st_mode & 0o077
        )
        with np.load(dest, allow_pickle=False) as data:
            v = data["vectors"]
            _check(
                data["ids"].tolist() == subset
                and v.shape == (len(subset), store.DIM)
                and np.isfinite(v).all()
                and np.max(np.abs(np.linalg.norm(v, axis=1) - 1)) < 1e-5
            )
            vectors.update(zip(subset, v, strict=True))
        if encode:
            print(
                len(vectors),
                len(keys),
                round(monotonic() - start, 1),
                unique[subset[-1]][0],
                flush=True,
            )
    return {uid: vectors[k] for uid, k in ids.items()}


if __name__ == "__main__":
    sys.addaudithook(pc._offline)
    os.umask(0o077)
    root = pc._root(None)
    if sys.argv[1:] not in ([], ["--recovery"]):
        raise SystemExit("Usage: python -m knowgraph.sentence_align_units [--recovery]")
    records, units, membership = recoveries(root) if sys.argv[1:] else originals(root)
    print(len(records), len(units), len(membership), flush=True)
    batches(root, units, encode=True)
