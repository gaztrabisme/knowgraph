"""Offline attestation of public calibration inputs. Never publish source material."""

from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat

from . import (
    annotations as ann,
    alignment_check as check,
    parallel_audit as old,
    pilot_judge as local,
    sentence_audit as audit,
    sentence_audit_recovery as rec,
)
from .parallel_audit import require
from .partner import simplified

SNAPSHOT = "6a10155bd14872b2f550c286b3ce319be10c4d4a40cd2956029c95a5ce55e3fe"
QUARANTINE = "515396e1c54f091595a93af78ab4ab69591219370575d433e98ac4ce82cdeaca"
LANGS = {("en", "vi"), ("en", "zh-Hans"), ("vi", "zh-Hans")}
KEYS = {"id", "a", "b"}


def read(path, private=True):
    path = Path(path).absolute()
    s = path.lstat()
    require(
        path.resolve() == path
        and stat.S_ISREG(s.st_mode)
        and s.st_uid == os.getuid()
        and (not private or not s.st_mode & 0o077)
        and 0 < s.st_size < 1 << 20,
        "Unsafe calibration artifact",
    )
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
        require(os.fstat(f.fileno()).st_ino == s.st_ino, "File replaced")
        raw = f.read(1 << 20)
    require(len(raw) == s.st_size, "Unstable artifact")
    return raw


def digest(raw):
    return sha256(raw).hexdigest()


def load(raw):
    return json.loads(raw.decode(), object_pairs_hook=local._unique)


def checked_db(home):
    path = home / "sentences/alignment.sqlite"
    require(
        audit.file_digest(path) == SNAPSHOT
        and audit.file_digest(home / "sentences/audit/quarantine.json") == QUARANTINE,
        "Release drift",
    )
    return audit._open(path)


def exclusions(home, db):
    """Rebuild known exposures from the two annotation sets and previous blind screens."""
    pilot = {
        s["passage_id"]
        for s in ann.load_version(home / "annotations" / ann.PILOT)["spans"]
    }
    excluded = pilot | {
        s["passage_id"]
        for s in ann.load_version(home / "annotations" / ann.HISTORICAL)["spans"]
    }
    docs, *_ = old.sources(home)
    source = home / "alignment/parallel.sqlite"
    check._read(source, old.BASELINE)
    current = home / "alignment/combined/parallel.sqlite"
    check._read(current, old.COMBINED)
    before = old._sidecar(source)
    final = old._sidecar(current)
    known = {e["block_id"] for e in before["edges"]}
    for data, skip in ((before, ()), (final, known)):
        refs = {}
        if not skip:
            old.samples(home, data, docs, refs)
        old.ordinary(home, data, docs, skip, refs)
        for a, b in old._pairs(data, set(refs.values())):
            excluded.update((a, b))
    base, denied = audit.baseline(home, docs)
    excluded.update(p for pair in denied for p in pair)
    units, membership = audit.read_units(db)
    texts = audit.documents(docs)
    recovered, _ = rec.recoveries(home)
    docs = audit.expanded_sources(docs, units, texts, recovered)
    visible = audit.visible_members(units, membership, texts)
    members = defaultdict(set)
    for pid, uid, x, y in membership:
        members[uid].add(pid)
    links = audit.projection(
        units,
        members,
        db.execute("select unit_id,target_id from edges"),
        denied,
        audit.previous_duplicates(home),
        visible,
    )
    choices = audit.candidate_sample(docs, links, base, pilot, supplement=True)
    for (a, b, group), pid in choices.items():
        excluded.add(pid)
        for u in links[pid, b]:
            excluded.update(members[u["unit_id"]])
        for row in base.get((pid, b), []):
            excluded.add(row["passage_id"])
    require(len(choices) == 8, "Prior screen drift")
    checked, context, _ = check.load_snapshot(home)
    locators = defaultdict(list)
    for d in [*checked.values(), *context.values()]:
        locators[d["source_sha256"]].append(audit.interval(d))
    for pid, d in docs.items():
        if any(
            x < d["end_offset"] and d["start_offset"] < y
            for x, y in locators.get(d["source_sha256"], ())
        ):
            excluded.add(pid)
    barred = {
        ann._norm(audit._slice(units[u], texts)) for u in units if members[u] & excluded
    }
    return excluded, base, visible, barred


def safe_text(s):
    require(
        type(s) is str
        and 12 <= len(s) <= 280
        and not re.search(
            r"(?i)[\d@#/<>{}\\|]|\.(?:org|net|com|edu)\b|\b(?:password|email|address|telephone|ignore previous|system prompt|mật khẩu|địa chỉ|số điện thoại)\b|密码|电话|地址|邮箱|身份证",
            s,
        ),
        "Unexpected source fields",
    )
    require(
        type(s) is str and 0 < len(s) <= 1800 and s.strip() == s and simplified(s),
        "Out of scope text",
    )
    require(
        not re.search(
            r"(?i)(?:[a-z][a-z0-9+.-]*://|www\.|@|(?:^|\s)[~]?/(?:Users|home|tmp|etc)/|[A-Z]:\\|[\x00-\x09\x0b-\x1f\x7f-\x9f]|[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]|<[^>]+>|\b[0-9a-f]{24,}\b|(?:\d[ -]?){9,}|\b(?:passage_id|work_id|source_sha256|session_id|private_key|api_key)\b)",
            s,
        ),
        "Disallowed data indicator",
    )


def blinded(raw):
    rows = load(raw)
    require(type(rows) is list and len(rows) == 42, "Wrong packet size")
    indexes = {}
    for row in rows:
        require(type(row) is dict and row.keys() == KEYS, "Unexpected packet keys")
        key = row["id"]
        require(
            type(key) is str
            and re.fullmatch("[0-9a-f]{16}", key)
            and key not in indexes,
            "Invalid blinded ID",
        )
        safe_text(row["a"])
        safe_text(row["b"])
        indexes[key] = row
    require(len({(r["a"], r["b"]) for r in rows}) == 42, "Duplicate pair")
    return indexes


def risks(a, b):
    def digits(s):
        return sorted(int(x) for x in re.findall(r"\d+", s))

    out = []
    if digits(a) != digits(b):
        out.append("digits")
    if bool(re.search("[?？]", a)) != bool(re.search("[?？]", b)):
        out.append("question")
    lens = [len("".join(s.split())) for s in (a, b)]
    if max(lens) > 5 * min(lens):
        out.append("extent")
    return out


def _source(db, s, text, excluded, recovered):
    uid = s["unit_id"]
    row = dict(db.execute("select * from units where unit_id=?", (uid,)).fetchone())
    require(
        not row.pop("duplicate") and row.items() <= s.items(),
        "Source metadata mismatch",
    )
    require(
        s["lang"] in old.LANGS
        and re.fullmatch("[a-z0-9_-]+", s["work_id"])
        and uid == audit.stable_id("s", *audit.identity(s), *audit.interval(s)),
        "Source changed",
    )
    pids = {
        p
        for (p,) in db.execute(
            "select passage_id from membership where unit_id=?", (uid,)
        )
    }
    require(pids and pids.isdisjoint(excluded), "Prior exposure")
    edition = recovered.get(s["work_id"]) if s["lang"] == "vi" else None
    if edition:
        require(
            audit.identity(edition) == audit.identity(s)
            and s["recovered"] is True
            and s["url"] == edition["url"]
            and s["provenance"] == edition["provenance"],
            "Invalid recovery",
        )
        doc = edition["text"]
    else:
        require(
            s["recovered"] is False and not s["url"] and not s["provenance"],
            "Unexpected recovery",
        )
        path = (
            ann.SOURCE
            / "markdown/philosophy"
            / (s["work_id"] + "." + s["lang"] + ".md")
        )
        doc = check._read(path, s["source_sha256"]).decode()
    a, b = audit.interval(s)
    require(
        b <= len(doc) and doc[a:b] == text and "text" not in s,
        "Text outside public source",
    )
    return pids


def verify_sources(home, rows, private):
    items = private["items"]
    require(
        private["version"] == 1
        and private["snapshot_sha256"] == SNAPSHOT
        and private["quarantine_sha256"] == QUARANTINE
        and items.keys() == rows.keys(),
        "Unbound packet",
    )
    recovered, _ = rec.recoveries(home)
    q = check._json(home / "sentences/audit/quarantine.json", QUARANTINE)
    observed = Counter()
    controls = Counter()
    seen = set()
    blocks = set()
    sources = set()
    with closing(checked_db(home)) as db:
        excluded, prior, visible, barred = exclusions(home, db)
        banned = {
            r[0]
            for a, b in q["pairs"]
            for r in db.execute(
                "select block_id from edges where unit_id=? and target_id=?", (a, b)
            )
        }
        banned.update(
            bid
            for bid, prev, after in db.execute(
                "select block_id,left_block,right_block from windows"
            )
            if {prev, after} & banned
        )
        for uid, meta in items.items():
            pair = meta["a"]["lang"], meta["b"]["lang"]
            require(pair in LANGS, "Unexpected language")
            tag = meta["stratum"]
            label = meta.get("control")
            if label is not None:
                require(
                    tag == "synthetic" and label in ("F", "P", "D"),
                    "Unexpected control",
                )
                controls[pair, label] += 1
                continue
            a, b = meta["a"], meta["b"]
            _source(db, a, rows[uid]["a"], excluded, recovered)
            _source(db, b, rows[uid]["b"], excluded, recovered)
            u, v = a["unit_id"], b["unit_id"]
            require(
                not {u, v} & seen
                and meta["block_id"] not in blocks
                and meta["block_id"] not in banned,
                "Repeated or rejected evidence",
            )
            seen.update((u, v))
            blocks.add(meta["block_id"])
            sources.update((a["work_id"], b["work_id"]))
            for x, y, lang in ((u, v, pair[1]), (v, u, pair[0])):
                edge = db.execute(
                    "select * from edges where unit_id=? and target_id=?", (x, y)
                ).fetchone()
                require(
                    edge
                    and edge["block_id"] == meta["block_id"]
                    and edge["cosine"] == meta["cosine"]
                    and edge["target_lang"] == lang,
                    "Changed public pairing",
                )
                if x == u:
                    require(edge["relation"] == meta["relation"], "Changed relation")
            require(
                meta["cross_work"] is (a["work_id"] != b["work_id"]), "Changed identity"
            )
            require(
                visible[u]
                and visible[v]
                and all(ann._norm(rows[uid][k]) not in barred for k in ("a", "b")),
                "Repeated exposed sentence",
            )
            require(
                meta["new"] is (not any((pid, pair[1]) in prior for pid in visible[u])),
                "Wrong prior status",
            )
            if tag == "new":
                require(meta["new"], "Prior slot misclassified")
            if tag == "split":
                require(meta["relation"] != "1:1", "Not a split block")
            if tag == "cross_work":
                require(meta["cross_work"], "Not a cross-publication item")
            if tag == "recovery":
                require(a["recovered"] or b["recovered"], "Not recovered")
            observed[pair] += 1
    require(
        len(sources) == 38
        and Counter(x["stratum"] for x in items.values())
        == dict(
            ordinary=13,
            split=7,
            new=6,
            marginal=6,
            cross_work=2,
            recovery=2,
            synthetic=6,
        ),
        "Sampler quotas changed",
    )
    require(
        observed == Counter({pair: 12 for pair in LANGS})
        and len(blocks) == 36
        and len(seen) == 72,
        "Unbalanced or repeated evidence",
    )
    require(
        len(controls) == 6
        and all(n == 1 for n in controls.values())
        and Counter(k[1] for k in controls) == {"F": 2, "P": 2, "D": 2},
        "Control balance",
    )
    return dict(
        public_pairs=len(blocks),
        source_units=len(seen),
        works=len(sources),
        excluded_passages=len(excluded),
        synthetic_controls=sum(controls.values()),
    )


RUBRIC = "6c78f2f18a7ef3ca3f895e7b63804b18ce991115ed72a152bd85018d1d69fbbf"
CONTROLS = "5aec3c4f6e6a4906e604c4fb01bac7d520d83ce2f3dbd6cbe854f6c09e65474b"


def packet(home):
    folder = home / "calibration"
    packet = read(folder / "blind.json")
    rubric = read(folder / "rubric.txt")
    raw = read(folder / "private.json")
    key = load(raw)
    rows = blinded(packet)
    require(
        ann._bytes(list(rows.values())) == packet and ann._bytes(key) == raw,
        "Unexpected extra payload",
    )
    require(
        digest(packet) == key["blind_sha256"]
        and digest(rubric) == key["rubric_sha256"] == RUBRIC,
        "Untrusted rubric or packet",
    )
    controls = []
    for token, meta in key["items"].items():
        if meta["control"] is not None:
            r = rows[token]
            controls.append(
                (meta["a"]["lang"], meta["b"]["lang"], meta["control"], r["a"], r["b"])
            )
    require(ann._digest(sorted(controls)) == CONTROLS, "Unverified controls")
    summary = verify_sources(home, rows, key)
    return dict(
        **summary,
        blind_sha256=digest(packet),
        rubric_sha256=digest(rubric),
        private_sha256=digest(raw),
        bytes=[len(packet), len(rubric)],
    )
