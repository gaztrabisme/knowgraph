"""Private source alignment proposals. This module never certifies translations."""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from urllib.parse import urlsplit

import numpy as np

from . import annotations as ann
from .ingest import REGISTRY_SHA256
from .partner import simplified
from .pilot_cases import offline
from .pilot_review import ORIGINAL_SHA, VI_SHA
from .store import database, check_vector_model

ARCHIVE = Path.home() / "Documents/Codex/2026-09-28/i-x20/work"
PLAN = "8a8014f362501491737b5d28544a4891314758dead90a03343078f6e4682166a"
STAGED = "68fbb3302bd0fdde3df19e790a75b93fe9e52da079dea5bfefac293f7bebfeed"
CANDIDATES = "d781629659f8e01f338ebaea44fd8d31dc035c361d900d58a7ab9e404e09cd5d"
# Each alias binds one exact source section title digest to a separate publication.
RELATED = {
    (
        "collected-fa-teachings-vol-xiii",
        "collected-fa-teachings-vol-xiii-zh-Hans-s04",
    ): (
        "d1e659ba8c20e761ea3b3b47b67f80614745f330d6602893a4a431e3b244d059",
        "giang-phap-tai-phap-hoi-mien-tay-my-quoc-2015",
    ),
    ("collected-fa-teachings-vol-xiv", "collected-fa-teachings-vol-xiv-s01"): (
        "76ff6dd13737317e3324341f98ce97be2be74754edc07dc09b8f6803afaf180a",
        "giang-phap-tai-phap-hoi-new-york-2016",
    ),
}


def check(ok):
    if not ok:
        raise ValueError("Inconsistent alignment evidence")


def pinned(path, digest):
    raw = ann._read(path)
    check(sha256(raw).hexdigest() == digest)
    return raw


def source_info(reg, plan, staged, wid, lang):
    meta = reg[wid][lang]
    check(meta["status"] == "included" and not meta.get("derived"))
    entry = plan[meta["manifest_output_id"]]
    chosen = staged[entry["source_item_id"]]
    url = entry["source_url"]
    expected = "gb" if lang == "zh-Hans" else lang
    check(
        lang in ann.LANGUAGES
        and entry["language"] == chosen["language"] == expected
        and chosen["chosen_source"] == url
    )
    check(
        urlsplit(url).scheme == "https"
        and urlsplit(url).netloc
        in {
            "en.falundafa.org",
            "vi.falundafa.org",
            "gb.falundafa.org",
            "vn.minghui.org",
        }
    )
    (src,) = [
        r
        for r in chosen["sources"]
        if r["url"] == url and r.get("status") in ("downloaded", "cached")
    ]
    file = ARCHIVE.parent / src["path"]
    check(file.resolve().is_relative_to(ARCHIVE / "cache/downloads"))
    pinned(file, src["sha256"])
    return dict(
        work_id=wid,
        lang=lang,
        edition=meta["edition"],
        manifest_output_id=entry["id"],
        source_item_id=entry["source_item_id"],
        url=url,
        archive_sha256=src["sha256"],
        archive_final_url=src.get("final_url"),
        via_proxy=urlsplit(src.get("final_url") or url).hostname == "r.jina.ai",
    )


def target(row, sections, reg):
    wid = row["work_id"]
    if reg[wid].get("vi", {}).get("status") == "included":
        return wid, "same_work"
    alias = RELATED.get((wid, row["chapter_id"]))
    if alias and sha256(sections[row["passage_id"]].encode()).hexdigest() == alias[0]:
        return alias[1], "related_work"
    return None, "missing"


def tokenize(t):
    matches = list(re.finditer(r"\w+", t, flags=re.UNICODE))
    return (
        [unicodedata.normalize("NFC", m.group().casefold()) for m in matches],
        np.array([m.start() for m in matches]),
        np.array([m.end() for m in matches]),
    )


def anchors(q, tokens):
    # Score every position by local word and phrase support. Downweight frequent words.
    n = len(q)
    freq = Counter(tokens)
    weights = {k: min(5, np.log((1 + len(tokens)) / (1 + freq[k]))) for k in set(q)}
    big = set(zip(q, q[1:]))
    tri = set(zip(q, q[1:], q[2:]))
    score = np.array(
        [
            weights.get(w, 0)
            * (0.22 + 0.8 * ((w, y) in big) + 1.2 * ((w, y, z) in tri))
            for w, y, z in zip(tokens, tokens[1:] + [""], tokens[2:] + ["", ""])
        ]
    )
    width = min(n, len(tokens))
    sums = np.cumsum(np.r_[0.0, score])
    return sums[width:] - sums[:-width], weights


def refine(q, tokens, center, weights):
    # Monotonic local alignment, with discounted gaps for paraphrases. Keep offsets
    # on the untouched source. Trace the first and last matching words.
    n = len(q)
    start = max(0, center - n)
    t = tokens[start : center + n + 1]
    idx = defaultdict(list)
    for j, w in enumerate(t):
        idx[w].append(j + 1)
    prev = np.zeros(len(t) + 1)
    hist = []
    # Prefix maximum implements the horizontal gap step for the complete row.
    costs = np.arange(len(prev)) * 0.38
    best = 0.0
    stop = None
    for i, w in enumerate(q):
        match = np.full(len(prev), -0.47)
        if idx[w]:
            match[idx[w]] = weights[w] * 0.45
        diag = np.r_[0.0, prev[:-1] + match[1:]]
        tmp = np.maximum(np.maximum(prev - 0.38, diag), 0.0)
        cur = np.maximum.accumulate(tmp + costs) - costs
        hist.append((cur, diag))
        j = int(cur.argmax())
        if cur[j] > best:
            best = cur[j]
            stop = i, j
        prev = cur
    if stop is None:
        return None
    i, j = stop
    pairs = []
    while i >= 0 and j > 0:
        cur, diag = hist[i]
        if cur[j] < 1e-6:
            break
        if abs(cur[j] - diag[j]) < 1e-6:
            if q[i] == t[j - 1]:
                pairs.append((i, start + j - 1))
            i -= 1
            j -= 1
        elif abs(cur[j] - cur[j - 1] + 0.38) < 1e-6:
            j -= 1
        else:
            i -= 1
    if len(pairs) < 2:
        return None
    a, b = pairs[-1]
    c, d = pairs[0]
    return (
        max(0, b - min(a, 8)),
        min(len(tokens), d + 1 + min(n - c - 1, 8)),
        len(pairs),
        a,
        n - 1 - c,
    )


def boundaries(text, starts, ends, left, right):
    a, b = int(starts[left]), int(ends[right - 1])
    # Closing punctuation belongs to the excerpt. Keep every interior newline.
    b += len(re.match(r"[.,!?…:;”’»)\]]*", text[b:])[0])
    return a, b


def evidence(meta, doc, row, start, end):
    check(
        0 <= start < end <= len(doc)
        and simplified(doc[start:end])
        and simplified(meta["edition"])
    )
    return dict(
        **meta,
        source_sha256=row["source_sha256"],
        chapter_id=row["chapter_id"],
        start_offset=start,
        end_offset=end,
        text=doc[start:end],
        before=doc[max(0, start - 240) : start],
        after=doc[end : end + 240],
        script_checked=True,
    )


def propose(aid, doc, vi, meta, sim, i):
    tokens, starts, ends = tokenize(doc)
    q = tokenize(aid)[0]
    check(len(q) >= 3 and len(tokens) >= 3)
    lex, weights = anchors(q, tokens)
    n = len(q)
    width = min(n, len(tokens))
    dense = sim[i]
    mids = np.array(
        [
            np.searchsorted(starts, (row["start_offset"] + row["end_offset"]) // 2)
            for row in vi
        ]
    )
    windows = []
    for c in np.argsort(-lex, kind="stable"):
        mid = int(c + width // 2)
        if all(abs(m - mid) > n * 0.6 for m in windows):
            windows.append(mid)
        if len(windows) >= 5:
            break
    windows.extend(int(mids[j]) for j in np.argsort(-dense, kind="stable")[:3])
    out = {}
    for center in windows:
        result = refine(q, tokens, center, weights)
        if result is None:
            continue
        left, r, hits, lost_l, lost_r = result
        if (left, r) in out:
            continue
        j = int(np.argmin(abs(mids - (left + r) // 2)))
        a, b = boundaries(doc, starts, ends, left, r)
        if not simplified(doc[a:b]):
            continue
        cand = evidence(meta, doc, vi[j], a, b)
        cov = round(2 * hits / (len(q) + r - left), 5)
        reverse = int((sim[:, j] > dense[j]).sum()) + 1
        rank = int((dense > dense[j]).sum()) + 1
        near = []
        for offset in (-1, 1):
            if 0 <= i + offset < len(sim):
                near.append(int(sim[i + offset].argmax()) - j)
        score = cov + float(dense[j]) * 0.32
        cand.update(
            lexical_coverage=cov,
            unmatched_edges=[lost_l, lost_r],
            dense_rank=rank,
            reverse_rank=reverse,
            dense_cosine=round(float(dense[j]), 6),
            neighbor_deltas=near,
            dense_margin=round(
                float(
                    dense[j]
                    - max([v for k, v in enumerate(dense) if abs(k - j) > 1], default=0)
                ),
                6,
            ),
            clipped=True,
            certified=False,
            score=round(score, 6),
        )
        out[left, r] = cand
    ranked = sorted(out.values(), key=lambda x: -x["score"])
    if not ranked:
        return []
    best = ranked[0]
    alt = next(
        (
            x
            for x in ranked
            if x["end_offset"] <= best["start_offset"]
            or x["start_offset"] >= best["end_offset"]
        ),
        None,
    )
    best["margin"] = round(best["score"] - alt["score"], 5) if alt else None
    return [best] + ([alt] if alt else [])


def build(home):
    p = home / "pilot"
    base = pinned(p / "review.html", ORIGINAL_SHA).decode()
    deck = json.loads(base.split('id="data">')[1].split("</script>")[0])
    translations = json.loads(pinned(p / "vietnamese.json", VI_SHA))
    spans = {
        s["text"]: s
        for s in ann.load_version(home / "annotations" / ann.PILOT)["spans"]
    }
    reg = {
        w["work_id"]: w["languages"]
        for w in json.loads(
            pinned(ann.SOURCE / "philosophy/works.json", REGISTRY_SHA256)
        )["works"]
    }
    plan = {
        x["id"]: x
        for x in json.loads(pinned(ARCHIVE / "final_plan.json", PLAN))["outputs"]
    }
    staged = {
        x["id"]: x
        for x in json.loads(pinned(ARCHIVE / "staged_sources.json", STAGED))["items"]
    }
    index = home / "index/study_partner"
    check_vector_model(index)
    rows = defaultdict(list)
    sections = {}
    with database(index) as db:
        for pid, w, lang, s, e, chapter, title, revision in db.execute(
            "select passage_id,work_id,lang,start_offset,end_offset,chapter_id,title,source_sha256 from passages order by start_offset"
        ).fetchall():
            rows[w, lang].append(
                dict(
                    start_offset=s,
                    end_offset=e,
                    chapter_id=chapter,
                    source_sha256=revision,
                    passage_id=pid,
                )
            )
            sections[pid] = title
    vectors = {}
    for file in sorted((index / "batches").glob("*.npz")):
        with np.load(file, allow_pickle=False) as vec:
            vectors.update(zip(vec["ids"].tolist(), vec["vectors"], strict=True))

    @lru_cache(maxsize=16)
    def matrix(w, lang):
        return np.stack([vectors[s["passage_id"]] for s in rows[w, lang]])

    @lru_cache(maxsize=16)
    def doc(w, lang):
        row = rows[w, lang][0]
        check(all(s["source_sha256"] == row["source_sha256"] for s in rows[w, lang]))
        return pinned(
            ann.SOURCE / f"markdown/philosophy/{w}.{lang}.md", row["source_sha256"]
        ).decode()

    out = {}
    for i, card in enumerate(deck["cards"]):
        for j, item in enumerate(card["passages"]):
            if item["lang"] == "vi":
                continue
            key = f"p{i}_{j}"
            row = spans[item["text"]]
            w, lang = row["work_id"], row["lang"]
            src = evidence(
                source_info(reg, plan, staged, w, lang),
                doc(w, lang),
                row,
                row["start_offset"],
                row["end_offset"],
            )
            check(src["text"] == item["text"] and src["edition"] == item["edition"])
            vid, relation = target(row, sections, reg)
            candidates = []
            if vid and reg[vid]["vi"]["status"] == "included":
                idx = next(
                    k
                    for k, r in enumerate(rows[w, lang])
                    if r["passage_id"] == row["passage_id"]
                )
                candidates = propose(
                    translations[key],
                    doc(vid, "vi"),
                    rows[vid, "vi"],
                    source_info(reg, plan, staged, vid, "vi"),
                    matrix(w, lang) @ matrix(vid, "vi").T,
                    idx,
                )
            out[key] = dict(
                id=key,
                related_work=vid if relation == "related_work" else None,
                source=src,
                candidates=candidates,
                status="candidate" if candidates else "missing",
                relation=relation,
            )
    check(len(out) == 40)
    return out


MAY = "9c1a1fb8b5b6bc6edb9a603bd6c815980796f18efa755b4800247d3f77aa9d48"
EXTRA = "be0fba609b31dabe785189fb0dcc81d437935cd248d9e99d4c8f46352af854cd"


def archive_recovery(data, home):
    """The registry starts at the second lecture. Require two matching captures."""
    key = "p1_3"
    row = data[key]
    wid = "teachings-at-conferences-in-the-united-states"
    check(row["source"]["work_id"] == wid)
    meta = row["candidates"][0]
    path = "work/cache/downloads/vi/da4e4f536dc2c118.html"
    earlier = (
        Path.home() / "Documents/Study/Falun/teachings/vi/other/gp-my-quoc-1997.md"
    )
    doc = pinned(ARCHIVE.parent / path, EXTRA).decode()
    may = pinned(earlier, MAY).decode()
    check(meta["archive_sha256"] == EXTRA and meta["url"] in may[:512])
    aid = json.loads(pinned(home / "pilot/vietnamese.json", VI_SHA))[key]
    q = tokenize(aid)[0]
    spans = []
    for original in (doc, may):
        t, starts, ends = tokenize(original)
        ls, w = anchors(q, t)
        left, right, hits, lost_l, lost_r = refine(
            q, t, int(ls.argmax()) + len(q) // 2, w
        )
        check(not lost_l and not lost_r)
        a, b = boundaries(original, starts, ends, left, right)
        spans.append((a, b, original[a:b]))
    a, b, text = spans[0]
    check(text == spans[1][2] and not re.search(r"[<>#{}*\[\]]", text))
    keep = {
        k: meta[k]
        for k in (
            "lang",
            "work_id",
            "edition",
            "manifest_output_id",
            "source_item_id",
            "url",
            "archive_sha256",
            "archive_final_url",
            "via_proxy",
        )
    }
    candidate = evidence(
        keep, doc, dict(chapter_id="archive-nyc-1997", source_sha256=EXTRA), a, b
    )
    candidate.update(
        source_kind="archive",
        archive_relative_path=path,
        may_sha256=MAY,
        may_start_offset=spans[1][0],
        may_end_offset=spans[1][1],
        lexical_coverage=round(2 * hits / (len(q) + right - left), 5),
        unmatched_edges=[0, 0],
        clipped=True,
        certified=False,
    )
    return {key: dict(row, candidates=[candidate])}


def edge_options(aid, source, candidate, end):
    """Compare variable cuts to a fixed context inside the candidate, in both languages."""
    text = candidate["before"] + candidate["text"] + candidate["after"]
    a = len(candidate["before"])
    b = a + len(candidate["text"])
    _, starts, ends = tokenize(text)
    i, j = np.searchsorted(starts, [a, b])
    refs = []
    width = min(18, int((j - i) // 3))
    if width < 9:
        return [], {}
    for r in (aid, source):
        m = list(re.finditer(r"[\u3400-\u9fff]|[a-zA-ZÀ-ỹ0-9]+", r))
        if len(m) < 4:
            return [], {}
        size = max(4, min(len(m), round(len(m) * width / (j - i))))
        refs.append(r[m[-size].start() :] if end else r[: m[size - 1].end()])
    opts = {}
    for delta in range(-9, 10):
        lft, rgt = (i + delta, i + width) if not end else (j - width, j + delta)
        if lft < 0 or lft >= rgt or rgt > len(starts):
            continue
        start, stop = boundaries(text, starts, ends, lft, rgt)
        edge = stop - b if end else start - a
        opts[edge] = (text[start:stop], delta)
    return refs, opts


def revisions(data, home):
    """Independent local edge search. No judge outputs or labels participate."""
    from .store import embed

    translations = json.loads(pinned(home / "pilot/vietnamese.json", VI_SHA))
    pending = []
    texts = []
    for key, row in sorted(data.items()):
        if not row["candidates"]:
            continue
        candidate = row["candidates"][0]
        if candidate["lexical_coverage"] < 0.25:
            continue
        for end, n in enumerate(candidate["unmatched_edges"]):
            if not n:
                continue
            refs, opts = edge_options(
                translations[key], row["source"]["text"], candidate, end
            )
            if not opts or 0 not in opts:
                continue
            pending.append((key, end, opts, len(texts)))
            texts.extend(refs + [x[0] for x in opts.values()])
    if not texts:
        return {}
    vec = embed(texts)
    fix = defaultdict(lambda: [0, 0])
    for key, end, opts, i in pending:
        matrix = vec[i + 2 : i + 2 + len(opts)]
        scores = matrix @ (vec[i] * 0.55 + vec[i + 1] * 0.45)
        baseline = scores[list(opts).index(0)]
        scores -= np.asarray([abs(v[1]) * 0.001 for v in opts.values()])
        delta = list(opts)[int(scores.argmax())]
        if max(scores) - baseline > 0.001:
            fix[key][end] = delta
    result = {}
    for key, (x, y) in fix.items():
        row = data[key]
        candidate = row["candidates"][0]
        doc = pinned(
            ann.SOURCE / f"markdown/philosophy/{candidate['work_id']}.vi.md",
            candidate["source_sha256"],
        ).decode()
        a = candidate["start_offset"] + x
        b = candidate["end_offset"] + y
        if not (0 <= a < b <= len(doc) and simplified(doc[a:b])):
            continue
        new = dict(
            candidate,
            start_offset=a,
            end_offset=b,
            text=doc[a:b],
            before=doc[max(0, a - 240) : a],
            after=doc[b : b + 240],
            edge_shifts=[x, y],
        )
        result[key] = dict(row, candidates=[new])
    return result


def main():
    sys.addaudithook(offline)
    os.umask(0o077)
    home = ann.home_dir()
    path = home / "pilot/alignment"
    check(path.resolve() == path)
    path.mkdir(mode=0o700, exist_ok=True)
    check(path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0)
    if sys.argv[1:] not in ([], ["--edges"]):
        raise SystemExit("Usage: python -m knowgraph.alignment [--edges]")
    if sys.argv[1:] == ["--edges"]:
        os.environ["KNOWGRAPH_DEVICE"] = "cpu"
        import torch

        torch.set_num_threads(4)
        data = json.loads(
            pinned(
                path / "candidates.json",
                CANDIDATES,
            )
        )
        write(path, "revisions.json", revisions(data, home))
        return
    data = build(home)
    for name, rows in (
        ("candidates.json", data),
        ("archive-candidates.json", archive_recovery(data, home)),
    ):
        write(path, name, rows)


def write(path, name, rows):
    payload = ann._bytes(rows)
    out = path / name
    if not out.exists():
        with tempfile.NamedTemporaryFile(dir=path) as f:
            f.write(payload)
            f.flush()
            os.fchmod(f.fileno(), 0o400)
            os.link(f.name, out)
    check(
        ann._read(out) == payload
        and out.stat().st_mode & 0o777 == 0o400
        and out.stat().st_uid == os.getuid()
    )
    print(
        name,
        sha256(payload).hexdigest(),
        Counter(r["status"] for r in rows.values()),
    )


if __name__ == "__main__":
    main()
