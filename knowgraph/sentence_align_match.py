"""Sentence-level evidence gates and distinct publication comparisons."""

from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
import json
from pathlib import Path
import re

import numpy as np

from . import parallel_corpus as pc
from .parallel_aliases import LEADS
from .parallel_corpus import _check

STAGED = "68fbb3302bd0fdde3df19e790a75b93fe9e52da079dea5bfefac293f7bebfeed"
STAGED_FILE = Path.home() / "Documents/Codex/2026-09-28/i-x20/work/staged_sources.json"


def useful(text):
    han = len(re.findall(r"[\u3400-\u9fff]", text))
    return han >= 2 or sum(c.isalpha() for c in text) - han >= 6


def clipped(text, a, b):
    if a == 0 and b == len(text):
        return False
    fragment = text[a:b]
    return not useful(fragment) or 2 * len("".join(fragment.split())) < len(
        "".join(text.split())
    )


def _day(n):
    chars = "零一二三四五六七八九"
    if n < 10:
        return chars[n]
    return (
        (chars[n // 10] if n >= 20 else "") + "十" + (chars[n % 10] if n % 10 else "")
    )


def dated(text, lang, when):
    if lang == "en":
        date = f"{when:%B} {when.day}, {when.year}"
    else:
        _check(lang == "zh-Hans")
        date = (
            "".join(_day(int(d)) for d in str(when.year))
            + "年"
            + _day(when.month)
            + "月"
            + _day(when.day)
            + "日"
        )
    return date in " ".join(text.split())


def mappings(works):
    """Anchor chapter leads to the correct distinct publication and event date."""
    source = STAGED_FILE.read_bytes()
    _check(pc.sha256(source).hexdigest() == STAGED)
    stage = {r["id"]: r for r in json.loads(source)["items"]}
    registry = json.loads((pc.DATA / "philosophy/works.json").read_bytes())["works"]
    for volume, en, zh, suffix in LEADS[-5:]:
        work = "collected-fa-teachings-vol-" + volume
        (pub,) = [r for r in registry if r["work_id"].endswith(suffix)]
        standalone = pub["work_id"]
        entry = stage[pub["languages"]["vi"]["manifest_output_id"]]
        _check(entry["language"] == "vi")
        when = datetime.strptime(entry["dates"][0], "%d-%m-%Y").date()
        if standalone not in works or work not in works or works[work].get("vi"):
            continue
        for lang, num in (("en", en), ("zh-Hans", zh)):
            if not num or lang not in works[work] or works[standalone].get(lang):
                continue
            candidates = [
                r for r in works[work][lang] if r["chapter_id"].endswith(f"-s{num:02d}")
            ]
            chapters = {r["chapter_id"] for r in candidates}
            if len(chapters) != 1:
                continue
            header = " ".join(r["text"] for r in candidates)[:2400]
            if dated(header, lang, when):
                yield (
                    work,
                    lang,
                    chapters.pop(),
                    standalone,
                    entry["id"],
                    when.isoformat(),
                    candidates,
                    works[standalone]["vi"],
                )


def prior_exclusions(home, memberships):
    data = (home / "alignment/audit/quarantine.json").read_bytes()
    _check(pc.sha256(data).hexdigest() == pc.QUARANTINE_SHA)
    pairs = json.loads(data)["pairs"]
    mapping = {pid: set() for pair in pairs for pid in pair}
    for pid, uid, *_ in memberships:
        if pid in mapping:
            mapping[pid].add(uid)
    _check(all(mapping.values()))
    return {(x, y) for p, q in pairs for x in mapping[p] for y in mapping[q]}


def dependent(blocks, windows):
    blocked = set(blocks)
    for bid, (_, _, _, left, right) in windows.items():
        if left in blocked or right in blocked:
            blocked.add(bid)
    return blocked


def _peak(left, right, vectors):
    matrix = np.stack([vectors[r["unit_id"]] for r in right if r["eligible"]])
    src = [r["unit_id"] for r in left if r["eligible"]]
    peaks = {}
    for i in range(0, len(src), 256):
        ids = src[i : i + 256]
        best = (np.stack([vectors[k] for k in ids]) @ matrix.T).max(axis=1)
        peaks.update(
            zip(ids, np.rint(best * pc.SCALE).astype(int).tolist(), strict=True)
        )
    return peaks


def _comparison(left, right, vectors, excluded, *, cross=False):
    """Return the primary and a paired count of links at original thresholds."""
    windows = {}
    slots, links = pc.align_pair(left, right, vectors, windows)
    if not links:
        return slots, [], {}, Counter()
    peaks = _peak(left, right, vectors) | _peak(right, left, vectors)
    revoked = set()
    weak = set()
    split = defaultdict(set)
    boundary = set()
    chapters = {r["unit_id"]: r["chapter_id"] for r in left + right}
    for x, y, lang, cos, m, n, near, rel, bid in links:
        split[bid, lang].add(chapters[y])
        if len(split[bid, lang]) > 1:
            boundary.add(bid)
        if (x, y) in excluded or (y, x) in excluded:
            revoked.add(bid)
        if rel == "1:1" and (
            cos < (0.72 if near else 0.74)
            or max(peaks[x], peaks[y]) - round(cos * pc.SCALE) > 10_000
        ):
            weak.add(bid)
        if cross and (rel != "1:1" or cos < 0.76 or min(m, n) < 0.025 or near == 0):
            weak.add(bid)
    revoked = dependent(revoked, windows)
    boundary = dependent(boundary, windows)
    weak = dependent(weak, windows)
    counts = Counter()
    accepted = []
    for x, y, lang, cos, m, n, near, rel, bid in links:
        if bid in revoked:
            slots[x, lang] = ("withheld", "prior_review")
        elif bid in boundary:
            slots[x, lang] = ("uncertain", "chapter_boundary")
        else:
            if not cross:
                counts["control_edges"] += 1
            if bid in weak:
                slots[x, lang] = ("uncertain", "precision_gate")
                continue
            if cross:
                slots[x, lang] = ("partial", "cross_work_overlap")
            accepted.append((x, y, lang, cos, m, n, near, rel, bid))
    if not cross:
        counts["control_slots"] = len(
            {
                (x, lang)
                for x, _, lang, *rest in links
                if rest[-1] not in revoked | boundary
            }
        )
    return (
        slots,
        accepted,
        {k: v for k, v in windows.items() if k not in revoked | weak | boundary},
        counts,
    )


def match(units, vectors, excluded, *, aliases=(), withheld=frozenset()):
    works = defaultdict(lambda: defaultdict(list))
    slots = {}
    edges = []
    windows = {}
    counts = Counter()
    leads = []
    for u in units:
        if u["duplicate"]:
            for lang in pc.LANGUAGES:
                if lang != u["lang"]:
                    slots[u["unit_id"], lang] = ("uncertain", "layout_duplicate")
            continue
        r = dict(
            u,
            passage_id=u["unit_id"],
            eligible=(u["kind"] != "heading" and useful(u["text"])),
        )
        works[u["work_id"]][u["lang"]].append(r)
    for w in sorted(works):
        by_lang = works[w]
        for rows in by_lang.values():
            rows.sort(key=lambda r: r["start_offset"])
            freq = Counter(pc._key(r["text"]) for r in rows)
            for r in rows:
                r["repeat"] = freq[pc._key(r["text"])] > 1
        for lang, r in combinations(pc.LANGUAGES, 2):
            left, right = by_lang.get(lang), by_lang.get(r)
            for src, target in ((left, r), (right, lang)):
                for row in src or []:
                    slots[row["unit_id"], target] = (
                        ("withheld", "target_script")
                        if (w, target) in withheld
                        else ("missing", "language_absent")
                    )
            if not left or not right:
                continue
            pair, links, ww, stats = _comparison(left, right, vectors, excluded)
            for key, value in pair.items():
                if value == ("withheld", "source_script"):
                    value = ("uncertain", "structure_or_fragment")
                if value == ("withheld", "target_script"):
                    value = ("uncertain", "no_usable_units")
                slots[key] = value
            edges.extend(links)
            windows.update(ww)
            counts.update(stats)
    counts.update(
        same_edges=len(edges),
        same_slots=sum(
            status in ("proposed", "partial") for status, _ in slots.values()
        ),
    )
    for *lead, left, right in mappings(works) if aliases is None else aliases:
        leads.append(lead)
        pair, links, ww, _ = _comparison(left, right, vectors, excluded, cross=True)
        _check(not ww)
        for x, _, lang, *_ in links:
            _check(slots[x, lang][0] == "missing")
            slots[x, lang] = pair[x, lang]
        edges.extend(links)
        counts["cross_edges"] += len(links)
    _check(len(slots) == len(units) * 2)
    return slots, edges, windows, counts, leads
