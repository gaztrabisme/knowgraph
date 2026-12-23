"""Build an unapproved, private judge-calibration pilot from local synthetic prompts."""

import json
import os
from collections import Counter
import re
import sys
from hashlib import sha256

from . import annotations as ann
from .partner import simplified
from .recall import FROZEN, fuse
from .store import LANGUAGES, directory

QUESTION_HASH = "aa2321bc3a5d32804dba9033d98405f0820517732cfcabe7bc1300a584007371"
COUNTS = dict(
    vi=8,
    en=4,
    vi_to_hans=8,
    hans_to_vi=6,
    cross_work=6,
    nuance=4,
    structural=4,
    ambiguous_negative=4,
    **{"zh-Hans": 6},
)


def _write(path, value):
    raw = ann._bytes(value)
    if path.exists():
        if path.is_symlink() or path.read_bytes() != raw:
            raise ValueError("Existing pilot file differs")
        return
    with path.open("xb") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(raw)


def questions(root):
    data = ann._read(root / "questions.json")
    if sha256(data).hexdigest() != QUESTION_HASH:
        raise ValueError("Question snapshot changed")
    rows = json.loads(data)
    if Counter(r["slice"] for r in rows) != COUNTS or any(
        r["language_filter"] not in LANGUAGES or not simplified(r["query"])
        for r in rows
    ):
        raise ValueError("Invalid pilot composition")
    return rows


def freeze(root, rows):
    from .ingest import vector_client
    from .retrieval import lexical, _dense
    from .store import embed

    path = directory("study_partner")
    vectors = embed([r["query"] for r in rows], query=True)
    client = vector_client(path)
    results = []
    try:
        for r, v in zip(rows, vectors, strict=True):
            lang = r["language_filter"]
            work = "hong-yin" if r["structure"] == "poem" else None
            a = lexical(path, r["query"], lang, work, 200)
            b = _dense(client, v, lang, work, 200)
            results.append({"lexical": a, "dense": b, "rrf": fuse(a, b, 200)})
    finally:
        client.close()
    _write(root / "frozen.json", dict(questions=QUESTION_HASH, pools=results))


def offline(event, args):
    if event in (
        "socket.connect",
        "socket.getaddrinfo",
        "socket.gethostbyname",
        "socket.sendto",
    ):
        raise RuntimeError("Network disabled")


POOL_HASH = "96a39c683987fcfd326fe7f06bba598365634fc70b3ba32be877eb6b19ab3a66"


def structure_ok(kind, span):
    text = span["text"]
    if kind == "poem":
        return span["work_id"] == "hong-yin" and len(text.splitlines()) >= 3
    if kind == "qa":
        return bool(
            re.search(
                r"\b(?:Question|Student|Disciple|Q|Hỏi|Đệ tử|Học viên)\s*[:：]",
                text,
                re.I,
            )
            and re.search(
                r"\b(?:Teacher|Master|Answer|A|Đáp|Sư phụ|Thầy|Giảng)\s*[:：]",
                text,
                re.I,
            )
        )
    return kind is None


def text_key(text):
    return re.sub(r"[\W_]+", "", ann._norm(text))


def check_questions(rows, historical):
    old = {text_key(r["query"]) for r in historical}
    keys = {text_key(r["query"]) for r in rows}
    if len(keys) != len(rows) or not keys or "" in keys or old & keys:
        raise ValueError("Repeated or empty question")


def overlap(row, intervals):
    return any(
        a < row["end_offset"] and row["start_offset"] < b
        for a, b in intervals.get(row["source_sha256"], ())
    )


def choose(req, pool, spans, unavailable, excluded_text, intervals, counts):
    selected = []
    works = set()
    cid = "pilot-" + ann._digest([req["query"], req["language_filter"]])[:24]
    streams = (
        pool["rrf"],
        pool["lexical"],
        pool["dense"],
        pool["rrf"][15:50],
        pool["rrf"],
        pool["dense"],
    )
    for order in streams:
        if len(selected) == 4:
            break
        for pid in order:
            if pid in unavailable:
                continue
            row = spans[pid]
            if row["lang"] != req["language_filter"]:
                raise ValueError("Filter mismatch")
            if req["slice"] == "cross_work" and row["work_id"] in works:
                continue
            if not structure_ok(req["structure"], row):
                continue
            key = text_key(row["text"])
            if not key or key in excluded_text or overlap(row, intervals):
                continue
            if not simplified(row["text"]) or not simplified(row["edition"]):
                continue
            selected.append(pid)
            works.add(row["work_id"])
            unavailable.add(pid)
            excluded_text.add(key)
            intervals.setdefault(row["source_sha256"], []).append(
                (row["start_offset"], row["end_offset"])
            )
            break
    if len(selected) < 3:
        raise ValueError(
            f"Too few candidates for {req['slice']} {req['language_filter']}"
        )
    ids = sorted(selected, key=lambda p: ann._digest([cid, p]))
    counts["chosen"] += len(ids)
    return dict(
        id=cid,
        query=req["query"],
        language_filter=req["language_filter"],
        slice=req["slice"],
        split="diagnostic",
        family="pilot-calibration",
        concept=cid,
        synthetic=True,
        candidate_ids=ids,
        shortlist=ids,
        approved=False,
        adjudicator=None,
        unanswerable=None,
    )


def build(home):
    root = home / "pilot"
    raw = ann._read(root / "frozen.json")
    if sha256(raw).hexdigest() != POOL_HASH:
        raise ValueError("Frozen retrieval changed")
    pools = json.loads(raw)["pools"]
    rows = questions(root)
    historical = ann.load_version(home / "annotations" / ann.HISTORICAL)
    check_questions(rows, historical["cases"])
    blocked = {s["passage_id"] for s in historical["spans"]} | set(
        historical["held_ids"]
    )
    targets = set()
    for key in ("main", "main/pairs"):
        src = home / "benchmark" / key.removeprefix("main").lstrip("/") / "pools.json"
        data = ann._read(src)
        if sha256(data).hexdigest() != FROZEN[key]:
            raise ValueError("Historical references changed")
        targets.update(r["gold"] for r in json.loads(data))
        if key == "main":
            retained = len(targets)
    blocked.update(targets)
    wanted = {pid for p in pools for ids in p.values() for pid in ids}
    spans = ann._source_rows(home, wanted | blocked)
    excluded_text = {text_key(spans[p]["text"]) for p in blocked}
    intervals = {}
    for pid in blocked:
        row = spans[pid]
        intervals.setdefault(row["source_sha256"], []).append(
            (row["start_offset"], row["end_offset"])
        )
    counts = Counter(
        retained_targets=retained,
        total_targets=len(targets),
        excluded_ids=len(blocked),
        retrieved_distinct=len(wanted),
        excluded_distinct=len(wanted & blocked),
    )
    for depth in (3, 40, 200):
        hitlists = [p["rrf"][:depth] for p in pools]
        counts[f"positions_{depth}"] = sum(map(len, hitlists))
        counts[f"excluded_{depth}"] = sum(p in blocked for ids in hitlists for p in ids)
        counts[f"all_excluded_{depth}"] = sum(set(ids) <= blocked for ids in hitlists)
        counts[f"targets_{depth}"] = sum(p in targets for ids in hitlists for p in ids)
    cases = []
    unavailable = blocked.copy()
    for req, pool in zip(rows, pools, strict=True):
        cases.append(
            choose(req, pool, spans, unavailable, excluded_text, intervals, counts)
        )
    selected = unavailable - blocked
    if len(selected) != counts["chosen"] or selected & targets:
        raise ValueError("Selection overlap")
    counts["works"] = len({spans[x]["work_id"] for x in selected})
    for c in cases:
        counts["cases_" + str(len(c["candidate_ids"]))] += 1
    dataset = dict(
        schema=1,
        verified_registry=True,
        synthetic=True,
        cases=sorted(cases, key=lambda c: c["id"]),
        spans=[spans[pid] for pid in sorted(selected)],
        judgments=[],
        held_ids=[],
    )
    if ann._digest(dataset) != ann.PILOT:
        raise ValueError("Pilot evidence changed")
    dest = ann.save_version(home / "annotations", dataset)
    loaded = ann.load_version(dest)
    if loaded["judgments"] or any(c["approved"] for c in loaded["cases"]):
        raise ValueError("Pilot contains unexpected labels")
    _write(root / "summary.json", dict(counts=counts, version=dest.name, slices=COUNTS))
    pointer = root / "version.txt"
    content = dest.name + "\n"
    if pointer.is_symlink():
        raise ValueError("Unsafe version pointer")
    if not pointer.exists():
        with pointer.open("x") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(content)
    elif pointer.read_text() != content:
        raise ValueError("Different pilot pointer exists")
    return dest.name, counts


def main():
    os.umask(0o077)
    sys.addaudithook(offline)
    home = ann.home_dir()
    root = home / "pilot"
    if (
        root.resolve() != root
        or not root.is_dir()
        or root.stat().st_uid != os.getuid()
        or root.stat().st_mode & 0o077
    ):
        raise ValueError("Private pilot directory required")
    if not (root / "frozen.json").exists():
        freeze(root, questions(root))
    version, counts = build(home)
    print(version, dict(counts))


if __name__ == "__main__":
    main()
