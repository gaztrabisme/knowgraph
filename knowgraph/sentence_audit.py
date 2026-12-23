"""Independent audit of local sentence correspondences. Reports never contain excerpts."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import math
import os
import sqlite3

from . import (
    alignment_check as check,
    annotations as ann,
    parallel_audit as old,
    pilot_judge as local,
)
from .goose import local_only
from .partner import home_dir, simplified
from .parallel_audit import require

BASE_METRICS = (9193, 21418, 1684)
FIELDS = ("work_id", "lang", "edition", "source_sha256")


def interval(span):
    a, b = span["start_offset"], span["end_offset"]
    require(type(a) is int and type(b) is int and 0 <= a < b, "Bad interval")
    return a, b


def identity(span):
    return tuple(span[k] for k in FIELDS)


def merge(ranges):
    out = []
    for a, b in sorted(ranges):
        require(0 <= a < b, "Invalid span")
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _size(ranges):
    return sum(b - a for a, b in merge(ranges))


def overlap(target, spans):
    """Score the exact union. Character offsets belong to one document revision."""
    grouped = defaultdict(list)
    for s in spans:
        grouped[identity(s)].append(interval(s))
    hit, n, extra = old.intersect(*interval(target), grouped.pop(identity(target), []))
    return hit, n, extra + sum(_size(r) for r in grouped.values())


def score(references, links):
    totals = Counter()
    for pid, ref in references.items():
        hit, n, extra = overlap(ref, links.get(pid, ()))
        totals["covered"] += hit
        totals["total"] += n
        totals["extra"] += extra
        totals["full" if hit == n else "partial" if hit else "zero"] += 1
        totals["exact_extent"] += int(hit == n and extra == 0)
    h, n, e = totals["covered"], totals["total"], totals["extra"]
    h0, n0, e0 = BASE_METRICS
    return dict(
        **totals,
        recall=h / n if n else None,
        precision=h / (h + e) if h + e else None,
        both_improve=n == n0 and h > h0 and h * e0 > h0 * e,
    )


def baseline(home, docs):
    source = home / "alignment/combined/parallel.sqlite"
    check._read(source, old.COMBINED)
    q = check._json(
        home / "alignment/audit/quarantine.json",
        "6c1d748811eb7c5e82186615d631e442c9e0d17d2665e2830f57edf31aa22c87",
    )
    require(q["snapshot_sha256"] == old.COMBINED, "Wrong baseline")
    initial = old._sidecar(source)
    raw, _, _ = old.released(initial, q["pairs"])
    links = defaultdict(list)
    for row in raw["edges"]:
        links[row["passage_id"], row["target_lang"]].append(docs[row["target_id"]])
    return links, {(x, y) for a, b in q["pairs"] for x, y in ((a, b), (b, a))}


def references(home, docs, base_links):
    originals = check._originals(home)
    checked = check.load_checked(home)
    available = {identity(r) for r in docs.values()}
    refs = {}
    for key, ref in checked.items():
        if ref["reviewed"] != "model_match" or identity(ref) not in available:
            continue
        pid = originals[key]["passage_id"]
        require(
            all(docs[pid][k] == originals[key][k] for k in check.FIELDS),
            "Source revision changed",
        )
        refs[pid] = ref
    tested = score(refs, {k: base_links.get((k, "vi"), []) for k in refs})
    require(
        len(refs) == 24
        and tuple(tested[k] for k in ("covered", "total", "extra")) == BASE_METRICS,
        "Baseline replay changed",
    )
    return refs, tested


def sample_controls(folder, run=False):
    local._private(folder)
    controls = folder / "controls.json"
    tasks = [old.compare_body(*x[:4]) for x in old.EXAMPLES]
    if run and not controls.exists():
        with local._client() as client, ThreadPoolExecutor(max_workers=2) as pool:
            state = local._ready(client, "qwen4", 2)
            rows = list(pool.map(lambda b: old._compare(client, b), tasks))
        local._write(controls, dict(state=state, rows=rows))
    data = local._read(controls)
    decisions = [old._decision(r, b) for r, b in zip(data["rows"], tasks, strict=True)]
    require(decisions == [x[-1] for x in old.EXAMPLES], "Correspondence control failed")
    return data["state"]


def documents(docs):
    result = {}
    for d in docs.values():
        k = identity(d)
        if k in result:
            continue
        wid, lang, edition, digest = k
        require(lang in old.LANGS and simplified(edition), "Unsupported edition")
        result[k] = check._read(
            ann.SOURCE / "markdown/philosophy" / f"{wid}.{lang}.md", digest
        ).decode()
    return result


def _key(pid, target):
    return sha256(ann._bytes(["sentence-pair-v1", pid, target])).digest()


def _signature(rows):
    values = defaultdict(list)
    for r in rows:
        values[identity(r)].append(interval(r))
    return sorted((k, merge(parts)) for k, parts in values.items())


def candidate_sample(docs, links, prior, excluded, supplement=False):
    """Hash-stratified sample. Skip any projected evidence overlapping pilot units."""
    barred = defaultdict(list)
    for pid in excluded:
        barred[identity(docs[pid])].append(interval(docs[pid]))
    choices = {}
    optional = defaultdict(list)
    for (pid, b), new in links.items():
        if not new or pid in excluded:
            continue
        source = docs[pid]
        a = source["lang"]
        if a >= b:
            continue
        previous = prior.get((pid, b), [])
        if _signature(new) == _signature(previous):
            continue
        if any(
            any(
                x < t["end_offset"] and t["start_offset"] < y
                for x, y in barred.get(identity(t), ())
            )
            for t in (*new, *previous)
        ):
            continue
        slot = (a, b, "revised" if previous else "new")
        current = choices.get(slot)
        if current is None or _key(pid, b) < _key(current, b):
            choices[slot] = pid
        if supplement and not previous:
            if any(t["work_id"] != source["work_id"] for t in new):
                optional["cross"].append((_key(pid, b), a, b, pid))
            elif any(t["chapter_id"].startswith("recovered-") for t in [source, *new]):
                optional["recovered"].append((_key(pid, b), a, b, pid))
    for tag, items in sorted(optional.items()):
        for _, a, b, pid in sorted(items):
            if pid not in choices.values():
                choices[a, b, tag] = pid
                break
    return choices


def presentation(rows, source_text):
    """Join only directly returned spans. Never fill intervening passages."""
    parts = []
    for doc, intervals in _signature(rows):
        for start, end in intervals:
            parts.append(source_text[doc][start:end])
    return "\n".join(parts)


def sample(home, docs, links, prior, source_text, run=False):
    folder = home / "sentences/audit"
    state = sample_controls(folder, run)
    excluded = {
        r["passage_id"]
        for r in ann.load_version(home / "annotations" / ann.PILOT)["spans"]
    }
    choices = candidate_sample(docs, links, prior, excluded, supplement=True)
    tasks = {}
    sample_ids = {}
    for (a, b, group), pid in sorted(choices.items()):
        for label, rows in (
            ("current", links[pid, b]),
            ("previous", prior.get((pid, b))),
        ):
            if not rows:
                continue
            key = "-".join((a, b, group, label))
            body = old.compare_body(
                a, docs[pid]["text"], b, presentation(rows, source_text)
            )
            tasks[key] = body
            sample_ids[key] = (pid, b)

    def path(key):
        return folder / (ann._digest(tasks[key]) + ".json")

    missing = list(
        {
            path(k): k
            for k in sorted(tasks, key=lambda k: path(k).name)
            if not path(k).exists()
        }.values()
    )
    if missing and run:
        with local._client() as client, ThreadPoolExecutor(max_workers=2) as pool:

            def examine(key):
                row = old._compare(client, tasks[key])
                local._write(path(key), row)

            for i in range(0, len(missing), 2):
                require(
                    local._ready(client, "qwen4", 2) == state,
                    "Model conditions changed",
                )
                list(pool.map(examine, missing[i : i + 2]))
                print(
                    "checked", min(i + 2, len(missing)), "of", len(missing), flush=True
                )
    outcomes = {}
    blocked = []
    for key, body in tasks.items():
        result = old._decision(local._read(path(key)), body)
        outcomes[key] = result
        if result in ("topic", "different", "uncertain") and key.endswith("-current"):
            blocked.append(sample_ids[key])
    return outcomes, blocked


def _verify_membership(units, docs, available, documents, registry_keys):
    """Rebuild all clip intersections using a sweep in exact Unicode offsets."""
    by_doc = defaultdict(list)
    clipped = defaultdict(list)
    for pid, r in docs.items():
        if r["eligible"]:
            by_doc[identity(r)].append(pid)
    for ids in by_doc.values():
        ids.sort(key=lambda pid: interval(docs[pid]))
    for uid, u in units.items():
        key = identity(u)
        start, end = interval(u)
        require(
            key in documents and end <= len(documents[key]) and u["lang"] in old.LANGS,
            "Unknown source revision",
        )
        text = documents[key][start:end]
        require(
            text.strip() and simplified(text) and simplified(u["edition"]),
            "Ineligible sentence",
        )
        if "text" in u:
            require(u["text"] == text, "Changed sentence")
        clipped[key].append(uid)
    expected = set()
    by_source = defaultdict(list)
    member_pids = defaultdict(set)
    for key, ids in clipped.items():
        pids = by_doc.get(key, [])
        text = documents[key]
        j = 0
        stop = 0
        for uid in sorted(ids, key=lambda k: interval(units[k])):
            unit = units[uid]
            start, end = interval(unit)
            require(stop <= start, "Overlapping source units")
            stop = end
            if key not in registry_keys:
                continue
            while j < len(pids) and docs[pids[j]]["end_offset"] <= start:
                j += 1
            cursor = start
            for i in range(j, len(pids)):
                pid = pids[i]
                d = docs[pid]
                if d["start_offset"] >= end:
                    break
                lo, hi = max(start, d["start_offset"]), min(end, d["end_offset"])
                require(d["chapter_id"] == unit["chapter_id"], "Crossed chapter")
                require(not text[cursor:lo].strip(), "Unapproved source bridge")
                cursor = hi
                if not text[lo:hi].strip():
                    continue
                expected.add((pid, uid, lo, hi))
                by_source[pid].append((lo, hi))
                member_pids[uid].add(pid)
            require(
                not text[cursor:end].strip() and uid in member_pids,
                "Unbound registry unit",
            )
    require(
        len(available) == len(expected) and set(available) == expected,
        "Membership data mismatch",
    )
    uncovered = Counter()
    for key, pids in by_doc.items():
        for pid in pids:
            start, end = interval(docs[pid])
            for left, right in by_source[pid] + [(end, end)]:
                gap = documents[key][start:left]
                if gap.strip():
                    uncovered[docs[pid]["lang"]] += len("".join(gap.split()))
                start = right
    return member_pids, uncovered


def _open(path):
    require(path.resolve() == path and path.is_file(), "Unsafe sidecar path")
    c = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    c.execute("PRAGMA trusted_schema=OFF")
    require(
        c.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Sidecar integrity"
    )
    c.row_factory = sqlite3.Row
    return c


def read_units(db):
    units = {}
    for row in db.execute("SELECT * FROM units"):
        d = dict(row)
        uid = d["unit_id"]
        require(
            uid not in units
            and d["kind"] in {"prose", "question", "answer", "verse", "heading"},
            "Unknown or duplicate unit",
        )
        units[uid] = d
    membership = [
        tuple(r)
        for r in db.execute(
            "SELECT passage_id,unit_id,start_offset,end_offset FROM membership"
        )
    ]
    return units, membership


def previous_duplicates(home):
    path = home / "alignment/combined/parallel.sqlite"
    check._read(path, old.COMBINED)
    with closing(_open(path)) as db:
        return dict(db.execute("SELECT passage_id,canonical_id FROM duplicates"))


def _evidence_key(doc, start, end):
    from .store import REVISION

    value = " ".join(doc[start:end].split())
    return sha256(("Document\n" + REVISION + "\n" + value).encode()).hexdigest()


def evidence_vectors(home, units, documents):
    """Recompute every vector cache key independently. Never load pickle content."""
    import numpy as np
    from .store import DIM

    import re

    groups = defaultdict(dict)
    locators = defaultdict(dict)
    for uid, d in units.items():
        key = _evidence_key(documents[identity(d)], *interval(d))
        recovered = d["chapter_id"].startswith("recovered-")
        if key not in groups[recovered]:
            text = _slice(d, documents)
            groups[recovered][key] = len(text.split()) + len(
                re.findall(r"[\u3400-\u9fff]", text)
            )
        locators[recovered][uid] = key
    result = {}
    for role, index in groups.items():
        ordered = sorted(index, key=lambda k: (index[k], k))
        vectors = {}
        for i in range(0, len(ordered), 1024):
            keys = ordered[i : i + 1024]
            name = sha256("".join(keys).encode()).hexdigest() + ".npz"
            path = home / "sentences/vectors" / name
            require(
                path.resolve() == path
                and path.stat().st_uid == os.getuid()
                and not path.stat().st_mode & 0o077
                and path.stat().st_size <= 5 * 1024**2,
                "Untrusted vector file",
            )
            with np.load(path, allow_pickle=False) as archive:
                require(archive["ids"].tolist() == keys, "Vector manifest mismatch")
                matrix = archive["vectors"]
                require(
                    matrix.shape == (len(keys), DIM)
                    and matrix.dtype == np.float32
                    and np.isfinite(matrix).all()
                    and (abs(np.linalg.norm(matrix, axis=1) - 1) < 1e-5).all(),
                    "Bad vector shape",
                )
                vectors.update(zip(keys, matrix, strict=True))
        result.update({uid: vectors[key] for uid, key in locators[role].items()})
    require(result.keys() == units.keys(), "Missing unit embedding")
    return result


def projection(units, members, edges, denied, duplicates, visible=None):
    """Only direct evidence may contribute a target to an original source interval."""
    projected = defaultdict(dict)
    for u, v in edges:
        left = members.get(u, ())
        right = members.get(v, ())
        require(
            not any(p in duplicates for p in (*left, *right)),
            "Excluded layout copy linked",
        )
        require(
            not any((a, b) in denied for a in left for b in right),
            "Resurrected rejection",
        )
        for pid in left:
            if visible is not None and pid not in visible.get(u, ()):
                continue
            projected[pid, units[v]["lang"]][v] = units[v]
    return {k: list(targets.values()) for k, targets in projected.items()}


def blocked_pairs(problems, edges, members, units):
    rejected = set(problems)
    return sorted(
        {
            tuple(sorted((u, v)))
            for u, v in edges
            if any((pid, units[v]["lang"]) in rejected for pid in members.get(u, ()))
        }
    )


def verify_order(units, blocks, excluded=()):
    sequences = defaultdict(list)
    for uid, r in units.items():
        if uid not in excluded:
            sequences[identity(r)].append(uid)
    order = {
        u: i
        for ids in sequences.values()
        for i, u in enumerate(sorted(ids, key=lambda uid: interval(units[uid])))
    }
    extents = defaultdict(list)
    for bid, pairs in blocks.items():
        a = {u for u, v in pairs}
        b = {v for u, v in pairs}
        require(
            len({(identity(units[x]), units[x]["chapter_id"]) for x in a}) == 1
            and len({(identity(units[x]), units[x]["chapter_id"]) for x in b}) == 1,
            "Mixed revision block",
        )
        x = sorted(order[k] for k in a)
        y = sorted(order[k] for k in b)
        require(
            x == list(range(x[0], x[-1] + 1)) and y == list(range(y[0], y[-1] + 1)),
            "Internal sequence gap",
        )
        seen = {next(iter(a))}
        while True:
            new = seen | {
                uid for u, v in pairs if u in seen or v in seen for uid in (u, v)
            }
            if new == seen:
                break
            seen = new
        require(seen == a | b, "Disconnected block")
        extents[identity(units[next(iter(a))]), identity(units[next(iter(b))])].append(
            (x[0], x[-1], y[0], y[-1])
        )
    for intervals in extents.values():
        left = right = -1
        for a, b, c, d in sorted(intervals):
            require(a > left and c > right, "Crossed or overlapping bilingual blocks")
            left, right = b, d


def file_digest(path):
    require(
        path.resolve() == path
        and path.is_file()
        and not path.stat().st_mode & 0o077
        and path.stat().st_uid == os.getuid(),
        "Unsafe artifact",
    )
    h = sha256()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as fh:
        for buf in iter(lambda: fh.read(4 << 20), b""):
            h.update(buf)
    return h.hexdigest()


def stable_id(prefix, *parts):
    return (
        prefix
        + "-"
        + sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()[:24]
    )


def _content(text):
    han = other = 0
    for c in text:
        if "\u3400" <= c <= "\u9fff":
            han += 1
        elif c.isalpha():
            other += 1
    return han >= 2 or other >= 6


def clip_visible(text, fragment):
    return _content(fragment) and 2 * len("".join(fragment.split())) >= len(
        "".join(text.split())
    )


def _slice(r, texts):
    x, y = interval(r)
    return texts[identity(r)][x:y]


def visible_members(units, membership, texts):
    result = defaultdict(set)
    for pid, uid, x, y in membership:
        r = units[uid]
        if interval(r) != (x, y):
            fragment = texts[identity(r)][x:y]
            require(simplified(fragment), "Unsafe clip")
            if not clip_visible(_slice(r, texts), fragment):
                continue
        result[uid].add(pid)
    return result


def source_checks(units, members, texts, duplicates):
    import unicodedata

    norm = {}
    counts = Counter()
    excluded = set()
    for uid, row in units.items():
        require(
            uid == stable_id("s", *identity(row), *interval(row)), "Changed sentence ID"
        )
        t = _slice(row, texts)
        isdup = any(p in duplicates for p in members.get(uid, ()))
        if "duplicate" in row:
            require(row["duplicate"] == isdup, "Layout flag")
        if isdup:
            excluded.add(uid)
            continue
        key = (
            identity(row),
            " ".join(unicodedata.normalize("NFKC", t).casefold().split()),
        )
        norm[uid] = key
        counts[key] += 1
    banned = excluded | {
        uid
        for uid, key in norm.items()
        if counts[key] > 1
        or units[uid]["kind"] == "heading"
        or not _content(_slice(units[uid], texts))
    }
    return excluded, banned


def _shape(a, b):
    return (
        "N:M"
        if min(a, b) > 1
        else ("1" if a == 1 else "N") + ":" + ("1" if b == 1 else "N")
    )


def check_alias(one, two):
    from .parallel_aliases import LEADS

    vi, other = (one, two) if one["lang"] == "vi" else (two, one)
    require(
        vi["lang"] == "vi" and other["lang"] in ("en", "zh-Hans"),
        "Unknown cross-work languages",
    )
    for volume, en, hans, suffix in LEADS[-5:]:
        section = en if other["lang"] == "en" else hans
        if (
            section
            and vi["work_id"].endswith(suffix)
            and other["work_id"] == "collected-fa-teachings-vol-" + volume
            and other["chapter_id"].endswith(f"-s{section:02}")
        ):
            return
    raise ValueError("Unexpected cross-work chapter")


def edge_checks(edges, units, slots, vectors, banned, strict=True):
    """Check reciprocity, thresholds and orientation of the graph and all direct slots."""
    by_id = defaultdict(list)
    targets = defaultdict(set)
    seeds = set()
    windows = set()
    for (a, b), row in edges.items():
        require(
            a in units and b in units and a not in banned and b not in banned,
            "Unusable endpoints",
        )
        x, y = units[a], units[b]
        require(
            a != b and row["target_lang"] == y["lang"] != x["lang"] and (b, a) in edges,
            "Non-reciprocal link",
        )
        back = edges[b, a]
        require(
            all(row[k] == back[k] for k in ("block_id", "neighbor_score", "cosine"))
            and row["margin"] == back["reverse_margin"]
            and ("N:M" if row["relation"] == "N:M" else row["relation"][::-1])
            == back["relation"],
            "Inconsistent reverse evidence",
        )
        sim, near = row["cosine"], row["neighbor_score"]
        floor = min(row["margin"], row["reverse_margin"])
        require(
            0.66 <= sim <= 1
            and near in (0, 0.5, 1)
            and all(
                math.isfinite(row[k]) and -1 <= row[k] <= 2
                for k in ("margin", "reverse_margin")
            ),
            "Invalid direct support",
        )
        if x["lang"] < y["lang"]:
            if vectors is not None:
                require(
                    abs(float(vectors[a] @ vectors[b]) - sim) < 2e-6,
                    "Cosine replay failed",
                )
            by_id[row["block_id"]].append((a, b))
        slot = (a, y["lang"])
        status, reason = slots[slot]
        targets[slot].add(b)
        cross = x["work_id"] != y["work_id"]
        direct = row["relation"] == "1:1"
        if cross:
            check_alias(x, y)
            require(
                direct
                and status == "partial"
                and reason == "cross_work_overlap"
                and near > 0
                and sim >= 0.76
                and floor >= 0.025,
                "Weak alias evidence",
            )
        elif direct:
            require(
                status == "proposed"
                and reason == "direct_anchor"
                and (not strict or sim >= (0.72 if near else 0.74)),
                "Weak direct evidence",
            )
        else:
            require(
                status == "partial" and reason in ("boundary_group", "anchored_window"),
                "Ungrounded interval",
            )
        if reason == "anchored_window":
            windows.add(row["block_id"])
        else:
            require(floor >= -0.012, "Weak individual margin")
            if sim >= 0.69 and floor >= 0.003 and (near > 0 or floor >= 0.025):
                seeds.add(row["block_id"])
    for bid, pairs in by_id.items():
        a = {u for u, v in pairs}
        b = {v for u, v in pairs}
        require(
            max(len(a), len(b)) <= 3 and bid == stable_id("b", sorted(a | b)),
            "Invalid ID or extent",
        )
        relation = _shape(len(a), len(b))
        require(
            all(edges[p]["relation"] == relation for p in pairs), "Invalid relation"
        )
        require((bid in seeds) ^ (bid in windows), "Missing seed")
    require(len(slots) == len(units) * 2, "Wrong slot count")
    for (uid, lang), (status, reason) in slots.items():
        require(
            uid in units and lang in old.LANGS and lang != units[uid]["lang"],
            "Unknown slot",
        )
        t = targets.get((uid, lang), set())
        require(
            status in {"proposed", "partial", "uncertain", "missing", "withheld"}
            and bool(t) == (status in ("proposed", "partial"))
            and len({edges[uid, v]["block_id"] for v in t}) <= 1,
            "Link state mismatch",
        )
    return by_id


def tables(db):
    slots = {}
    for uid, lang, status, reason, flag in db.execute(
        "SELECT unit_id,target_lang,status,reason,certified FROM slots"
    ):
        require((uid, lang) not in slots and flag == 0, "Duplicate or certified slot")
        slots[uid, lang] = status, reason
    edges = {}
    for r in db.execute("SELECT * FROM edges"):
        k = r["unit_id"], r["target_id"]
        require(k not in edges, "Duplicate direct edge")
        edges[k] = dict(r)
    return slots, edges


def quarantine(folder, digest, pairs, create=False):
    obj = {"snapshot_sha256": digest, "pairs": [list(k) for k in sorted(pairs)]}
    data = ann._bytes(obj)
    path = folder / "quarantine.json"
    if create and not path.exists():
        import tempfile

        with tempfile.NamedTemporaryFile(dir=folder) as fh:
            fh.write(data)
            fh.flush()
            os.fchmod(fh.fileno(), 0o400)
            os.fsync(fh.fileno())
            os.link(fh.name, path)
    require(ann._read(path) == data, "Unverified quarantine")
    return file_digest(path)


def expanded_sources(docs, units, texts, recovered):
    """Create only the recovered singleton memberships whose source can be replayed."""
    by_work = defaultdict(list)
    for uid, r in units.items():
        if identity(r) not in texts:
            require(
                r["work_id"] in recovered
                and identity(r) == identity(recovered[r["work_id"]]),
                "Unreviewed edition",
            )
            by_work[r["work_id"]].append(uid)
    require(by_work.keys() == recovered.keys(), "Missing recovered edition")
    # The baseline suppresses unsimplified metadata independently of body text.
    expanded = {
        pid: dict(d, title=None) if d.get("title") and not simplified(d["title"]) else d
        for pid, d in docs.items()
    }
    for wid, ids in by_work.items():
        rev = recovered[wid]
        s = rev["text"]
        texts[identity(rev)] = s
        cursor = 0
        for uid in sorted(ids, key=lambda k: interval(units[k])):
            row = units[uid]
            x, y = interval(row)
            require(
                cursor <= x < y <= len(s)
                and not s[cursor:x].strip()
                and uid not in expanded
                and row["chapter_id"] == rev["chapter_id"],
                "Recovery extent",
            )
            expanded[uid] = dict(row, passage_id=uid, text=s[x:y], eligible=True)
            cursor = y
        require(not s[cursor:].strip(), "Recovery tail")
    return expanded


def inspect_sources(home, docs, units, membership):
    from .sentence_audit_recovery import recoveries

    texts = documents(docs)
    recovered, counts = recoveries(home)
    original_ids = set(docs)
    docs = expanded_sources(docs, units, texts, recovered)
    members, missing = _verify_membership(units, docs, membership, texts, texts.keys())
    require(not missing, "Source gap")
    duplicates = previous_duplicates(home)
    excluded, banned = source_checks(units, members, texts, duplicates)
    visible = visible_members(units, membership, texts)
    details = dict(
        units=len(units),
        original_passages=len(original_ids),
        recovered_units=len(docs) - len(original_ids),
        editions=counts,
        units_by_language=dict(Counter(d["lang"] for d in units.values())),
        skipped_layout=len(excluded),
        ineligible=len(banned),
        memberships=len(membership),
        multiple_members=sum(len(v) > 1 for v in members.values()),
        clipped=sum(interval(units[u]) != (x, y) for _, u, x, y in membership),
        suppressed_clips=len(membership) - sum(map(len, visible.values())),
        uncovered_nonspace=sum(missing.values()),
    )
    return docs, texts, members, visible, duplicates, excluded, banned, details


def release_view(edges, slots, pairs, windows):
    """Withhold both sides of every blocked block and dependent windows."""
    blocked = {edges[tuple(p)]["block_id"] for p in pairs}
    while True:
        extended = blocked | {
            bid
            for bid, r in windows.items()
            if r["left_block"] in blocked or r["right_block"] in blocked
        }
        if extended == blocked:
            break
        blocked = extended
    keep = {}
    fresh = dict(slots)
    for (u, v), r in edges.items():
        if r["block_id"] in blocked:
            fresh[u, r["target_lang"]] = "withheld", "independent_review"
        else:
            keep[u, v] = r
    require(
        all(
            (v, u) in keep and fresh[u, r["target_lang"]] == slots[u, r["target_lang"]]
            for (u, v), r in keep.items()
        ),
        "Inconsistent quarantine",
    )
    return keep, fresh, blocked


def enrich(edges, units, windows, comparisons):
    fields = (
        "work_id",
        "lang",
        "chapter_id",
        "standalone_id",
        "publication_id",
        "event_date",
    )
    witnesses = {row[:4]: dict(zip(fields, row, strict=True)) for row in comparisons}
    result = dict(edges)
    for (u, v), row in edges.items():
        a, b = units[u], units[v]
        if a["work_id"] != b["work_id"]:
            chapter, work = (a, b) if b["lang"] == "vi" else (b, a)
            proof = witnesses[
                chapter["work_id"],
                chapter["lang"],
                chapter["chapter_id"],
                work["work_id"],
            ]
            result[u, v] = dict(row, comparison=proof)
        elif row["block_id"] in windows:
            window = dict(windows[row["block_id"]])
            if a["lang"] > b["lang"]:
                window["margin"], window["reverse_margin"] = (
                    window["reverse_margin"],
                    window["margin"],
                )
            result[u, v] = dict(row, window=window)
    return result


def audit_api(home, docs, units, membership, visible, edges, slots, texts):
    from . import sentence_align as api

    by_slot = defaultdict(list)
    clips = defaultdict(list)
    for uid, t in edges:
        by_slot[uid, units[t]["lang"]].append(t)
    for pid, u, x, y in membership:
        clips[pid].append((x, y, u))

    def unit(r, uid):
        d = units[uid]
        require(
            d.items() <= r.items() and r["text"] == _slice(d, texts), "Unit readback"
        )

    def inspect(row, uid, small):
        unit(row["source"], uid)
        require(
            row["slots"].keys() == old.LANGS - {units[uid]["lang"]},
            "API slot identities",
        )
        for lang, d in row["slots"].items():
            status, reason = ("withheld", "small_clip") if small else slots[uid, lang]
            require(
                d["certified"] is False
                and d["cross_work"] is (reason == "cross_work_overlap")
                and (d["status"], d["reason"]) == (status, reason),
                "Incorrect API status",
            )
            expected = (
                []
                if small
                else sorted(
                    by_slot.get((uid, lang), ()), key=lambda t: interval(units[t])
                )
            )
            for target, e, tid in zip(
                d["targets"], d["evidence"], expected, strict=True
            ):
                unit(target, tid)
                require(e == edges[uid, tid], "Changed evidence")

    seen = set()
    for row in api.iter_units(home=home):
        uid = row["source"]["unit_id"]
        require(uid not in seen, "Duplicate API unit")
        inspect(row, uid, False)
        seen.add(uid)
    require(seen == units.keys(), "Missing API unit")
    pids = set()
    for row in api.iter_records(home=home):
        s = row["source"]
        pid = s["passage_id"]
        d = docs[pid]
        require(
            pid not in pids
            and identity(d) == identity(s)
            and interval(d) == interval(s)
            and s["chapter_id"] == d["chapter_id"]
            and d["eligible"] == s["eligible"]
            and s["text"] == (d["text"] if d["eligible"] else None),
            "Changed source",
        )
        pids.add(pid)
        for part, (x, y, u) in zip(row["units"], sorted(clips[pid]), strict=True):
            require((part["clip_start"], part["clip_end"]) == (x, y), "Wrong clip")
            inspect(part, u, pid not in visible.get(u, ()))
    require(pids == docs.keys(), "Incomplete passage API")
    return dict(units=len(seen), passages=len(pids), memberships=len(membership))


def check_metadata(db, docs, units, membership, slots, edges):
    from . import sentence_audit_recovery as rec, store

    meta = dict(db.execute("select key,value from meta"))
    for key, items in (
        ("passages", docs),
        ("units", units),
        ("membership", membership),
        ("slots", slots),
        ("edges", edges),
    ):
        require(meta[key] == str(len(items)), "Stale sidecar counts")
    require(
        meta["registry"] == old.REGISTRY_SHA256
        and meta["baseline"] == old.COMBINED
        and meta["recovery"] == rec.MANIFEST
        and meta["revision"] == store.REVISION
        and meta["staged"] == rec.STAGED
        and meta["prior_quarantine"]
        == "6c1d748811eb7c5e82186615d631e442c9e0d17d2665e2830f57edf31aa22c87",
        "Stale inputs",
    )
    seen = set()
    for row in db.execute("SELECT * FROM passages"):
        pid = row["passage_id"]
        d = docs[pid]
        require(
            pid not in seen and all(d.get(k) == row[k] for k in row.keys()),
            "Passage source metadata mismatch",
        )
        seen.add(pid)
    require(
        seen == docs.keys()
        and db.execute("PRAGMA foreign_key_check").fetchone() is None,
        "Missing foreign key",
    )
    return meta


def summary(edges, slots, docs, refs, links):
    return dict(
        projected=score(refs, {p: links.get((p, "vi"), []) for p in refs}),
        directed_links=len(edges),
        linked_unit_slots=sum(t in ("partial", "proposed") for t, r in slots.values()),
        statuses=dict(Counter(s for s, r in slots.values())),
        passage_slots=len(links),
        by_language=dict(Counter(docs[p]["lang"] + "→" + lang for p, lang in links)),
        cross_work_pairs=sum(r == "cross_work_overlap" for s, r in slots.values()) // 2,
    )


def retained_access(prior, final, docs):
    """Compare original source slots only. A link is access, not a verified label."""
    original = {
        k for k in final if not docs[k[0]]["chapter_id"].startswith("recovered-")
    }
    same = original & prior.keys()
    added = original - prior.keys()
    lost = prior.keys() - original
    return dict(
        earlier_slots=len(prior),
        current_slots=len(original),
        retained=len(same),
        gained=len(added),
        lost=len(lost),
        recovered_sources=len(final) - len(original),
        new_to_recovery=sum(
            any(d["chapter_id"].startswith("recovered-") for d in final[k])
            for k in added
        ),
        revised_extents=sum(_signature(prior[k]) != _signature(final[k]) for k in same),
    )


def audit(home, run=False, release=False, reader=False):
    from . import sentence_audit_evidence as evidence

    folder = home / "sentences"
    path = folder / "alignment.sqlite"
    output = folder / "audit"
    digest = file_digest(path)
    require(
        check._read(folder / "alignment.sha256") == (digest + "\n").encode(),
        "Sidecar checksum",
    )
    docs, *_ = old.sources(home)
    prior, denied = baseline(home, docs)
    with closing(_open(path)) as db:
        units, membership = read_units(db)
        docs, texts, members, visible, duplicates, excluded, banned, stats = (
            inspect_sources(home, docs, units, membership)
        )
        print("Source reconstruction complete", stats, flush=True)
        slots, edges = tables(db)
        meta = check_metadata(db, docs, units, membership, slots, edges)
        windows = {r["block_id"]: dict(r) for r in db.execute("SELECT * FROM windows")}
        comparisons = [tuple(r) for r in db.execute("SELECT * FROM comparisons")]
    blocks = edge_checks(edges, units, slots, None, banned)
    verify_order(units, blocks, excluded)
    require(
        {
            r["block_id"]
            for (u, v), r in edges.items()
            if slots[u, r["target_lang"]][1] == "anchored_window"
        }
        == windows.keys(),
        "Wrong pooled manifest",
    )
    links = projection(units, members, edges, denied, duplicates, visible)
    print("Graph checked", len(blocks), len(links), flush=True)
    with ThreadPoolExecutor(max_workers=2) as workers:
        screening = workers.submit(sample, home, docs, links, prior, texts, run)
        matrix = workers.submit(
            evidence.check,
            home,
            units,
            edges,
            blocks,
            windows,
            comparisons,
            excluded,
            banned,
            texts,
            meta,
        )
        refs, tested = references(home, docs, prior)
        raw = summary(edges, slots, docs, refs, links)
        print("Before screening", raw, flush=True)
        proof = matrix.result()
        print("Evidence verified", proof, flush=True)
        outcomes, problem = screening.result()
    pairs = blocked_pairs(problem, edges, visible, units)
    filtered, states, blocked = release_view(edges, slots, pairs, windows)
    final = projection(units, members, filtered, denied, duplicates, visible)
    require(not set(problem) & final.keys(), "Residual semantic conflict")
    require(digest == file_digest(path), "Snapshot changed")
    q = quarantine(output, digest, pairs, create=run)
    result = dict(
        snapshot_sha256=digest,
        quarantine_sha256=q,
        source=stats,
        vectors=proof,
        baseline=tested,
        raw=raw,
        screening=outcomes,
        comparable_passages=retained_access(prior, final, docs),
        blocked_pairs=len(pairs),
        blocked_blocks=len(blocked),
        released=summary(filtered, states, docs, refs, final),
    )
    old._write_once(output / "metrics.json", result)
    print("Screen complete", json.dumps(result, sort_keys=True), flush=True)
    if release or reader:
        filtered = enrich(filtered, units, windows, comparisons)
    if release:
        result["api"] = audit_api(
            home, docs, units, membership, visible, filtered, states, texts
        )
        old._write_once(output / "api.json", result["api"])
    if reader:
        from .sentence_audit_reader import browser

        result["reader"] = browser(
            home, docs, units, membership, visible, filtered, states, texts
        )
        old._write_once(
            output / ("reader-" + result["reader"]["revision"] + ".json"),
            result["reader"],
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument(
        "--screen",
        action="store_true",
        help="Run missing checks on local Qwen4 and freeze release exclusions",
    )
    options.add_argument(
        "--release", action="store_true", help="Replay default official reader API"
    )
    options.add_argument(
        "--reader",
        action="store_true",
        help="Replay default API and validate generated pages",
    )
    args = parser.parse_args()
    local_only()
    os.umask(0o077)
    result = audit(home_dir(), args.screen, args.release or args.reader, args.reader)
    print(
        json.dumps(
            {k: result[k] for k in ("api", "reader") if k in result}, sort_keys=True
        )
    )


if __name__ == "__main__":
    main()
