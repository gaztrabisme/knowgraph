"""Controlled additions to bilingual alignment. No pilot labels or downstream judgments."""

from hashlib import sha256
import numpy as np

from .parallel_corpus import Block, Edge, SCALE, _check, _id

FOUR_UP = "fd77179474938bc0ef30905d3af9b4dcda2d881e41aeb614fd9af51eeec0a3fb"


def repeated_page(doc, first, second):
    """Require two exact slices inside nearly adjacent multi-line duplicate runs."""
    if first["chapter_id"] != second["chapter_id"] or first["text"] != second["text"]:
        return None
    a, b = first["start_offset"], first["end_offset"]
    c, d = second["start_offset"], second["end_offset"]
    if (
        not (0 <= a < b <= c < d <= len(doc))
        or doc[a:b] != first["text"]
        or doc[c:d] != second["text"]
    ):
        return None
    gap = c - a
    left, right = a, b
    while left > 0 and doc[left - 1] == doc[left + gap - 1]:
        left -= 1
    while right + gap < len(doc) and doc[right] == doc[right + gap]:
        right += 1
    length = right - left
    lines = doc[left:right].count("\n") + 1
    if length >= 350 and length >= gap - 9 and lines >= 3:
        return gap, length, lines
    return None


def layout_exclusions(rows, doc):
    """Applies only to the pinned four-up document. Never alters the source store."""
    _check(sha256(doc.encode()).hexdigest() == FOUR_UP)
    ordered = sorted(rows, key=lambda r: r["start_offset"])
    excluded = {}
    for i, r in enumerate(ordered):
        _check(
            r["work_id"] == "zhuan-falun"
            and r["lang"] == "zh-Hans"
            and r["source_sha256"] == FOUR_UP
            and r["edition"].startswith("4合1 / ")
        )
        if r["passage_id"] in excluded:
            continue
        for second in ordered[i + 2 : i + 5]:
            proof = repeated_page(doc, r, second)
            if proof:
                excluded[second["passage_id"]] = (r["passage_id"], *proof)
    return excluded


def _block_id(block, left, right):
    return _id(
        "b",
        sorted(
            r["passage_id"]
            for r in left[block.x : block.x + block.n]
            + right[block.y : block.y + block.m]
        ),
    )


def _pooled(rows, vectors):
    # Every contiguous eligible interval within a single chapter competes.
    keys = []
    values = []
    for i in range(len(rows)):
        for n in range(1, min(3, len(rows) - i) + 1):
            end = rows[i + n - 1]
            if (
                not end["eligible"]
                or end["repeat"]
                or end["chapter_id"] != rows[i]["chapter_id"]
            ):
                break
            vec = vectors[i : i + n].sum(axis=0)
            norm = np.linalg.norm(vec)
            if norm > 1e-9:
                keys.append((i, n))
                values.append(vec / norm)
    return {k: i for i, k in enumerate(keys)}, np.array(keys), np.array(values)


def _holes(path):
    # Each interval is bounded by two blocks. Allow a boundary extension into
    # one unused neighbor only if a third, unchanged block brackets the union.
    for idx, (a, b) in enumerate(zip(path, path[1:])):
        x, y = a.x + a.n, a.y + a.m
        n, m = b.x - x, b.y - y
        if max(n, m) > 3 or n + m == 0:
            continue
        if min(n, m) > 0:
            if n + m > 2:
                yield (x, y, n, m), idx, idx + 1, None
        else:
            if idx > 0 and a.n + n <= 3 and a.m + m <= 3:
                yield (a.x, a.y, a.n + n, a.m + m), idx - 1, idx + 1, idx
            if idx + 2 < len(path) and b.n + n <= 3 and b.m + m <= 3:
                yield (x, y, b.n + n, b.m + m), idx, idx + 2, idx + 1


def _competitors(vectors, options, keys):
    lookup, intervals, all_vec = options
    scores = np.rint(vectors @ all_vec.T * SCALE).astype(np.int32)
    results = []
    for row, key in zip(scores, keys, strict=True):
        start, n = key
        outside = (intervals[:, 0] + intervals[:, 1] <= start) | (
            intervals[:, 0] >= start + n
        )
        value = int(row[lookup[key]])
        rival = int(row[outside].max(initial=0))
        results.append((value, value - rival, int(row.max()) - value))
    return results


def _direct(coords, signals):
    x, y, n, m = coords
    s, a, b, dx, dy, near = signals
    # Require actual cross-language evidence for every emitted pair, including
    # both ends. Sparse N:M blocks never imply the missing Cartesian edges.
    cells = []
    for i in range(x, x + n):
        for j in range(y, y + m):
            if s[i, j] >= 660000 and max(dx[i, j], dy[i, j]) <= 55000:
                cells.append(
                    Edge(
                        i,
                        j,
                        int(s[i, j]),
                        int(a[i, j]),
                        int(b[i, j]),
                        int(near[i, j]),
                        False,
                    )
                )
    if len(cells) < n + m - 1:
        return ()
    if (cells[0].x, cells[0].y) != (x, y) or (cells[-1].x, cells[-1].y) != (
        x + n - 1,
        y + m - 1,
    ):
        return ()
    xs = {x}
    ys = {y}
    for _ in range(n + m):
        for e in cells:
            if e.x in xs or e.y in ys:
                xs.add(e.x)
                ys.add(e.y)
    if len(xs) != n or len(ys) != m:
        return ()
    return tuple(cells)


def extend(path, left, right, a, b, signals, windows):
    if len(path) < 2:
        return path
    lp = _pooled(left, a)
    rp = _pooled(right, b)
    options = []
    for coords, i, j, replacing in _holes(path):
        x, y, n, m = coords
        if (x, n) not in lp[0] or (y, m) not in rp[0]:
            continue
        u, v = path[i], path[j]
        if max(x - u.x - u.n, y - u.y - u.m, v.x - x - n, v.y - y - m) > 2:
            continue
        cells = _direct(coords, signals)
        if not cells:
            continue
        if replacing is not None:
            old = path[replacing]
            if not {(e.x, e.y) for e in old.edges} <= {(e.x, e.y) for e in cells}:
                continue
        options.append((coords, i, j, replacing, cells))
    if not options:
        return path
    lk = [(x, n) for (x, _, n, _), *_ in options]
    rk = [(y, m) for (_, y, _, m), *_ in options]
    forward = _competitors(lp[2][[lp[0][k] for k in lk]], rp, rk)
    reverse = _competitors(rp[2][[rp[0][k] for k in rk]], lp, lk)
    accepted = []
    for index, (opt, fc, rc) in enumerate(zip(options, forward, reverse, strict=True)):
        coords, i, j, replacing, cells = opt
        sim = min(fc[0], rc[0])
        if sim < 720000 or min(fc[1], rc[1]) < 15000 or max(fc[2], rc[2]) > 15000:
            continue
        if replacing is not None:
            old = path[replacing]
            original = lp[2][lp[0][old.x, old.n]] @ rp[2][rp[0][old.y, old.m]]
            if sim < round(original * SCALE) + 3000:
                continue
        quality = sim + min(fc[1], rc[1])
        accepted.append((-quality, index, sim, fc[1], rc[1]))
    protected = set()
    removed = set()
    added = []
    for _, index, score, f, r in sorted(accepted):
        coords, i, j, replacing, cells = options[index]
        if i in removed or j in removed or replacing in (protected | removed):
            continue
        x, y, n, m = coords
        if any(
            (x < t.x + t.n and x + n > t.x) or (y < t.y + t.m and y + m > t.y)
            for t in added
        ):
            continue
        block = Block(*coords, cells, score)
        protected.update((i, j))
        if replacing is not None:
            removed.add(replacing)
        added.append(block)
        windows[_block_id(block, left, right)] = (
            score / SCALE,
            f / SCALE,
            r / SCALE,
            _block_id(path[i], left, right),
            _block_id(path[j], left, right),
        )
    return sorted(
        [b for idx, b in enumerate(path) if idx not in removed] + added,
        key=lambda b: b.x,
    )
