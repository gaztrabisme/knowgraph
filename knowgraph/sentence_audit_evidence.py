"""Independent reconstruction of accepted evidence from versioned local vectors."""

from collections import defaultdict
from datetime import date, datetime
from hashlib import sha256
import re

import numpy as np

from .parallel_audit import require
from . import sentence_audit_recovery as rec


def _number(x):
    digits = "零一二三四五六七八九"
    if x < 10:
        return digits[x]
    q, r = divmod(x, 10)
    return ("" if q == 1 else digits[q]) + "十" + (digits[r] if r else "")


def verify_dates(comparisons, units, by_edition, texts):
    from .sentence_audit import _slice, check_alias

    reg = {
        w["work_id"]: w
        for w in rec.check._json(
            rec.ann.SOURCE / "philosophy/works.json", rec.REGISTRY_SHA256
        )["works"]
    }
    staged = {
        r["id"]: r
        for r in rec.check._json(rec.ARCHIVE / "staged_sources.json", rec.STAGED)[
            "items"
        ]
    }
    verified = set()
    for w, lang, chapter, vi, pub, iso in comparisons:
        when = date.fromisoformat(iso)
        require(
            staged[pub]["language"] == "vi"
            and pub == reg[vi]["languages"]["vi"]["manifest_output_id"]
            and when == datetime.strptime(staged[pub]["dates"][0], "%d-%m-%Y").date(),
            "Cross-publication date",
        )
        ids = [u for u in by_edition[w, lang] if units[u]["chapter_id"] == chapter]
        require(
            bool(ids) and (w, "vi") not in by_edition and (vi, lang) not in by_edition,
            "Unneeded cross-publication",
        )
        check_alias(units[ids[0]], units[by_edition[vi, "vi"][0]])
        head = " ".join(_slice(units[u], texts) for u in ids)[:2400]
        if lang == "en":
            token = f"{when:%B} {when.day}, {when.year}"
        else:
            token = (
                "".join(_number(int(d)) for d in str(when.year))
                + "年"
                + _number(when.month)
                + "月"
                + _number(when.day)
                + "日"
            )
        require(
            re.search(
                r"(?<!\d)" + re.escape(token) + r"(?!\d)", " ".join(head.split())
            ),
            "Missing publication date",
        )
        verified.add((w, lang, chapter, vi))
    return verified


def _rival(scores, index):
    value = max(
        scores[: max(0, index - 1)].max(initial=-1000000),
        scores[index + 2 :].max(initial=-1000000),
    )
    return 0 if value == -1000000 else int(value)


def verify_pair(left, right, pairs, edges, allowed, banned, vectors, windows):
    """Round once, then recompute disjoint rivals, local support and actual peaks."""
    score = np.empty((len(left), len(right)), dtype=np.int32)
    dst = np.stack([vectors[p] for p in right])
    for i in range(0, len(left), 256):
        source = np.stack([vectors[p] for p in left[i : i + 256]])
        score[i : i + 256] = np.rint((source @ dst.T) * 1e6).astype(np.int32)
    score[[k not in allowed for k in left], :] = -1000000
    score[:, [k not in allowed for k in right]] = -1000000
    row = score.max(axis=1)
    col = score.max(axis=0)
    pos = {p: i for seq in (left, right) for i, p in enumerate(seq)}

    def facts(i, j):
        v = int(score[i, j])
        return (
            v - _rival(score[i, :], j),
            v - _rival(score[:, j], i),
            max(row[i], col[j]) - v,
        )

    def core(i, j):
        if (
            not (0 <= i < len(left) and 0 <= j < len(right))
            or score[i, j] < 690000
            or left[i] in banned
            or right[j] in banned
        ):
            return False
        m, n, lag = facts(i, j)
        return min(m, n) >= 3000 and lag <= 16000

    for bid, cells in pairs.items():
        anchored = False
        for u, v in cells:
            i, j = pos[u], pos[v]
            r = edges[u, v]
            m, n, lag = facts(i, j)
            require(
                (score[i, j], m, n)
                == tuple(
                    round(r[key] * 1e6)
                    for key in ("cosine", "margin", "reverse_margin")
                ),
                "Wrong disjoint rival",
            )
            near = sum(
                any(
                    core(i + direction * x, j + direction * y)
                    for x in (1, 2)
                    for y in (1, 2)
                )
                for direction in (-1, 1)
            )
            require(near / 2 == r["neighbor_score"], "Wrong neighboring anchors")
            require(
                lag
                <= (
                    10000
                    if r["relation"] == "1:1"
                    else 55000
                    if bid in windows
                    else 36000
                ),
                "Peak deficit",
            )
            if core(i, j) and (near or min(m, n) >= 25000):
                anchored = True
        require(anchored or bid in windows, "Missing bidirectional anchor")


def _pool(seq, vectors, banned, units):
    starts = []
    ends = []
    means = []
    for x, u in enumerate(seq):
        for y in range(x, min(x + 3, len(seq))):
            if (
                seq[y] in banned
                or units[u]["chapter_id"] != units[seq[y]]["chapter_id"]
            ):
                break
            starts.append(x)
            ends.append(y)
            means.append(sum(vectors[v] for v in seq[x : y + 1]))
    m = np.stack(means)
    return (
        np.array(starts),
        np.array(ends),
        m / np.linalg.norm(m, axis=1, keepdims=True),
    )


def pooled(left, right, pairs, windows, banned, units, vectors):
    selected = pairs.keys() & windows.keys()
    if not selected:
        return
    pos = {p: i for seq in (left, right) for i, p in enumerate(seq)}
    extents = {}
    for bid, cells in pairs.items():
        x = [pos[u] for u, v in cells]
        y = [pos[v] for u, v in cells]
        extents[bid] = min(x), max(x), min(y), max(y)
    for bid in selected:
        row = windows[bid]
        lo, hi = row["left_block"], row["right_block"]
        require(
            {lo, hi} <= pairs.keys() - windows.keys() and len(pairs[bid]) >= 2,
            "Missing flanks",
        )
        x, y, z, t = extents[bid]
        gaps = (
            x - extents[lo][1],
            z - extents[lo][3],
            extents[hi][0] - y,
            extents[hi][2] - t,
        )
        require(1 <= min(gaps) <= max(gaps) <= 3, "Nonlocal flanks")
    for src, dst, name in ((left, right, "margin"), (right, left, "reverse_margin")):
        starts, ends, pool = _pool(dst, vectors, banned, units)
        for bid in sorted(selected):
            x, y, z, t = extents[bid]
            if name == "reverse_margin":
                x, y, z, t = z, t, x, y
            center = sum(vectors[u] for u in src[x : y + 1])
            values = np.rint((pool @ (center / np.linalg.norm(center))) * 1e6).astype(
                np.int32
            )
            (v,) = values[(starts == z) & (ends == t)]
            alt = values[(ends < z) | (starts > t)].max(initial=0)
            require(
                v == round(windows[bid]["pooled_cosine"] * 1e6)
                and v >= 720000
                and v - alt == round(windows[bid][name] * 1e6)
                and v - alt >= 15000
                and values.max() - v <= 15000,
                "Failed pooled evidence",
            )


def check(
    home, units, edges, blocks, windows, comparisons, excluded, banned, texts, meta
):
    from .sentence_audit import evidence_vectors, _slice, _content

    vectors = evidence_vectors(home, units, texts)
    h = sha256()
    for uid in sorted(vectors):
        h.update(uid.encode())
        h.update(vectors[uid].astype("<f4", copy=False).tobytes())
        vectors[uid] = vectors[uid].astype(np.float64)
    require(h.hexdigest() == meta["vectors"], "Vector fingerprint changed")
    sequences = defaultdict(list)
    allowed = set()
    for uid, r in units.items():
        if uid in excluded:
            continue
        sequences[r["work_id"], r["lang"]].append(uid)
        if r["kind"] != "heading" and _content(_slice(r, texts)):
            allowed.add(uid)
    for seq in sequences.values():
        seq.sort(key=lambda p: units[p]["start_offset"])
    dated = verify_dates(comparisons, units, sequences, texts)
    paired = defaultdict(dict)
    for bid, cells in blocks.items():
        a, b = (units[x] for x in cells[0])
        x = a["work_id"], a["lang"]
        y = b["work_id"], b["lang"]
        c = d = None
        if x[0] != y[0]:
            vi, other = (a, b) if a["lang"] == "vi" else (b, a)
            require(
                (other["work_id"], other["lang"], other["chapter_id"], vi["work_id"])
                in dated,
                "Undated alias",
            )
            if a is other:
                c = other["chapter_id"]
            else:
                d = other["chapter_id"]
        paired[x, y, c, d][bid] = cells
    for (x, y, c, d), pairs in paired.items():
        left = [u for u in sequences[x] if not c or units[u]["chapter_id"] == c]
        right = [u for u in sequences[y] if not d or units[u]["chapter_id"] == d]
        verify_pair(left, right, pairs, edges, allowed, banned, vectors, windows)
        pooled(left, right, pairs, windows, banned, units, vectors)
    return dict(
        fingerprint=h.hexdigest(),
        comparisons=len(comparisons),
        active_slices=len(paired),
        pooled_blocks=len(windows),
    )
