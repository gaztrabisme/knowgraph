"""Private turn ledger, clarification inbox and protected review queue."""

from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import unicodedata
import uuid

from .partner import validated

_SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
 id TEXT PRIMARY KEY, identity TEXT NOT NULL UNIQUE, text TEXT NOT NULL,
 source_event TEXT NOT NULL, created_at TEXT NOT NULL, resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL, user TEXT NOT NULL,
 assistant TEXT NOT NULL, passage_ids TEXT NOT NULL, clarification_id TEXT REFERENCES questions(id),
 recorded_at TEXT NOT NULL, valid_from TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
 event_id TEXT PRIMARY KEY REFERENCES events(id), concept TEXT NOT NULL, active INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, diff TEXT NOT NULL, created_at TEXT NOT NULL,
 approved INTEGER CHECK (approved IN (0,1)), decided_at TEXT, UNIQUE(kind,diff)
);
"""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _key(text):
    return (
        " ".join(unicodedata.normalize("NFC", text).casefold().split())
        .rstrip("?？")
        .strip()
    )


def _terms(text):
    key = _key(text)
    words = set(re.findall(r"[^\W_]+", re.sub(r"[\u3400-\u9fff]", " ", key)))
    words -= {
        "a",
        "an",
        "the",
        "is",
        "it",
        "how",
        "what",
        "in",
        "of",
        "to",
        "and",
        "or",
        "why",
        "do",
        "you",
        "một",
        "là",
        "cho",
        "và",
        "về",
        "được",
        "đó",
        "của",
        "trong",
        "thế",
        "nào",
        "gì",
        "tôi",
        "bạn",
        "có",
        "không",
    }
    for phrase in re.findall(r"[\u3400-\u9fff]+", key):
        width = min(2, len(phrase))
        words.update(phrase[i : i + width] for i in range(len(phrase) - width + 1))
    return words


def _rows(cursor):
    rows = []
    for row in cursor:
        item = dict(row)
        if "passage_ids" in item:
            item["passage_ids"] = json.loads(item["passage_ids"])
        rows.append(item)
    return rows


class Memory:
    """One transaction per operation. Only checked, consolidated events enter notebook history."""

    def __init__(self, root: Path):
        root = Path(root)
        if root.is_symlink():
            raise ValueError("Unsafe private directory")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = root.resolve(strict=True)
        if (
            not self.root.is_dir()
            or self.root.stat().st_uid != os.getuid()
            or self.root in {Path("/"), Path.home()}
        ):
            raise ValueError("Invalid notebook root")
        self.root.chmod(0o700)
        self.path = self.root / "memory.sqlite"
        with self._db() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _db(self):
        if self.root.resolve() != self.root or any(
            Path(str(self.path) + suffix).is_symlink()
            for suffix in ("", "-wal", "-shm", "-journal")
        ):
            raise ValueError("Unsafe private storage")
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            meta = os.fstat(fd)
            if (
                not stat.S_ISREG(meta.st_mode)
                or meta.st_nlink != 1
                or meta.st_uid != os.getuid()
            ):
                raise ValueError("Invalid notebook file")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            yield db

    def record(
        self,
        session_id: str,
        user: str,
        assistant: str,
        passage_ids: list[str],
        clarification_id: str | None = None,
        *,
        valid_from: str | None = None,
    ) -> str:
        if (
            not isinstance(session_id, str)
            or not session_id.strip()
            or not validated(user)
            or not validated(assistant)
            or not isinstance(passage_ids, list)
            or any(
                not isinstance(p, str) or not re.fullmatch(r"[\w.:-]{1,400}", p)
                for p in passage_ids
            )
        ):
            raise ValueError("Invalid event")
        if valid_from is not None:
            date = datetime.fromisoformat(valid_from)
            if date.tzinfo is None:
                raise ValueError("Use a time zone for valid_from")
            valid_from = date.astimezone(timezone.utc).isoformat()
        event_id = str(uuid.uuid4())
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                clarification_id is not None
                and not db.execute(
                    "SELECT 1 FROM questions WHERE id=? AND resolved_at IS NULL",
                    (clarification_id,),
                ).fetchone()
            ):
                raise ValueError("Unknown or resolved clarification")
            stamp = _now()
            db.execute(
                "INSERT INTO events VALUES (?,?,?,?,?,?,?,?)",
                (
                    event_id,
                    session_id,
                    user,
                    assistant,
                    json.dumps(list(dict.fromkeys(passage_ids))),
                    clarification_id,
                    stamp,
                    valid_from or stamp,
                ),
            )
        return event_id

    def events(self):
        with self._db() as db:
            return _rows(db.execute("SELECT * FROM events ORDER BY rowid"))

    def consolidate(self, *, verified_ids=None):
        """Index questions once. Preserve both answers even when their content conflicts."""
        added = opened = resolved = 0
        verified = None if verified_ids is None else set(verified_ids)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if verified is not None:
                for row in db.execute(
                    "SELECT event_id FROM history WHERE active=1"
                ).fetchall():
                    if row[0] not in verified:
                        db.execute(
                            "UPDATE history SET active=0 WHERE event_id=?", (row[0],)
                        )
            for event in _rows(db.execute("SELECT * FROM events ORDER BY rowid")):
                eid = event["id"]
                text = event["user"].strip()
                if event["clarification_id"]:
                    resolved += db.execute(
                        "UPDATE questions SET resolved_at=? WHERE id=? AND resolved_at IS NULL",
                        (event["recorded_at"], event["clarification_id"]),
                    ).rowcount
                if text.endswith(("?", "？")):
                    if _key(text) and not event["clarification_id"]:
                        opened += db.execute(
                            """INSERT INTO questions VALUES (?,?,?,?,?,NULL)
                            ON CONFLICT(identity) DO NOTHING""",
                            (
                                str(uuid.uuid4()),
                                _key(text),
                                text,
                                eid,
                                event["recorded_at"],
                            ),
                        ).rowcount
                    continue
                if event["passage_ids"] and (verified is None or eid in verified):
                    added += db.execute(
                        """INSERT INTO history VALUES (?,?,1)
                            ON CONFLICT(event_id) DO NOTHING""",
                        (eid, event["passage_ids"][0]),
                    ).rowcount
                    if verified is not None:
                        db.execute(
                            "UPDATE history SET active=1 WHERE event_id=? AND active=0",
                            (eid,),
                        )
        return {"added": added, "opened": opened, "resolved": resolved}

    def questions(self, query=""):
        with self._db() as db:
            rows = _rows(
                db.execute("""SELECT q.id,q.text,q.created_at,e.passage_ids
                  FROM questions q JOIN events e ON e.id=q.source_event
                  WHERE q.resolved_at IS NULL ORDER BY q.rowid""")
            )
        if not query.strip():
            return rows
        tokens = _terms(query)
        scores = [(len(tokens & _terms(q["text"])), q) for q in rows]
        return [row for n, row in sorted(scores, key=lambda pair: -pair[0]) if n]

    def history(self, concept=""):
        with self._db() as db:
            return _rows(
                db.execute(
                    """SELECT h.event_id,h.concept,e.user AS note,e.recorded_at,
                    e.valid_from,e.passage_ids FROM history h JOIN events e ON e.id=h.event_id
                    WHERE h.active=1 AND (?='' OR h.concept=?) ORDER BY e.rowid""",
                    (concept, concept),
                )
            )

    def propose(self, kind, diff):
        if not validated(kind) or not validated(diff):
            raise ValueError("Invalid proposal")
        with self._db() as db:
            db.execute(
                """INSERT INTO proposals VALUES (?,?,?,?,NULL,NULL)
                ON CONFLICT(kind,diff) DO NOTHING""",
                (str(uuid.uuid4()), kind, diff, _now()),
            )
            return db.execute(
                "SELECT id FROM proposals WHERE kind=? AND diff=?", (kind, diff)
            ).fetchone()[0]

    def proposals(self):
        with self._db() as db:
            return _rows(
                db.execute(
                    "SELECT id,kind,diff,created_at FROM proposals WHERE approved IS NULL ORDER BY rowid"
                )
            )

    def decide(self, proposal_id: str, approve: bool) -> bool:
        if type(approve) is not bool:
            return False
        with self._db() as db:
            return (
                db.execute(
                    """UPDATE proposals SET approved=?,decided_at=?
                WHERE id=? AND approved IS NULL""",
                    (int(approve), _now(), proposal_id),
                ).rowcount
                == 1
            )

    def decision(self, proposal_id: str) -> bool | None:
        with self._db() as db:
            row = db.execute(
                "SELECT approved FROM proposals WHERE id=?", (proposal_id,)
            ).fetchone()
            return None if row is None or row[0] is None else bool(row[0])
