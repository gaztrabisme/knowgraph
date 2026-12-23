"""Private web-only conversation ledger. No remote provider or personal MCP tools."""

from datetime import datetime, timedelta, timezone
import json
import re
import time
from uuid import uuid4

from . import study_evidence as evidence
from .partner import resolve_work, validated
from .reflection import reflect

SCHEMA = """
CREATE TABLE IF NOT EXISTS reader_settings(name TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reflections(id TEXT PRIMARY KEY,text TEXT NOT NULL,
 created_at TEXT NOT NULL,origin TEXT REFERENCES turns(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS chats(
 id TEXT PRIMARY KEY,title TEXT NOT NULL,updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turns(
 id TEXT PRIMARY KEY,cid TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
 body TEXT NOT NULL,searchable TEXT NOT NULL,created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS thread_turns ON turns(cid,created_at);
CREATE TABLE IF NOT EXISTS traces(
 id TEXT PRIMARY KEY,turn_id TEXT UNIQUE NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL,payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS trace_date ON traces(created_at);
CREATE TABLE IF NOT EXISTS marks(
 turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
 passage_id TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(turn_id,passage_id)
);
CREATE TABLE IF NOT EXISTS feedback(
 id TEXT PRIMARY KEY,turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
 passage_id TEXT,flag TEXT NOT NULL,text TEXT NOT NULL,created_at TEXT NOT NULL,
 result_id TEXT REFERENCES turns(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS regression(
 feedback_id TEXT PRIMARY KEY REFERENCES feedback(id) ON DELETE CASCADE,
 observed TEXT NOT NULL,proposal TEXT NOT NULL,reviewed INTEGER CHECK(reviewed IN (0,1))
);
"""
VERSION = "web-1"
CONSENT = "full-review-v2"
DEFAULTS = dict(
    lang="vi",
    profile="legacy",
    include_english=False,
    include_chinese=False,
    passages_only=False,
    work="auto",
    display_name="",
)
_CORRECTION = re.compile(
    r"^(?:(?:no|actually|sorry|không|không phải (?:đoạn|câu|bài) (?:này|đó)|sai (?:rồi|đoạn))\s*[,.:!–-]?\s*)?"
    r"(?:(?:(?:i (?:meant|mean|was (?:thinking of|looking for)))|(?:(?:ý (?:mình|tôi) là|(?:mình|tôi) (?:đang )?(?:nghĩ đến|muốn tìm|muốn nói|nói đến|nhớ đến))))\s*[:,-]?\s*)",
    re.I,
)
_UNCLEAR = re.compile(
    r"^(?:không(?: phải)?(?: (?:đoạn|câu|bài) (?:này|đó))?|sai(?: rồi)?|no|not (?:that|this)(?: one| passage)?|wrong(?: passage)?)[.!,?… ]*$",
    re.I,
)
_MORE = re.compile(
    r"^(?:show (?:me )?)?(?:more|another|what else|anything else|any other|thêm|tiếp|còn|đoạn khác|tìm thêm|còn nữa|nữa)\b",
    re.I,
)


def now():
    return datetime.now(timezone.utc).isoformat()


def ident():
    return str(uuid4())


def pack(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def one(db, sql, *args):
    row = db.execute(sql, args).fetchone()
    if row is None:
        raise ValueError("Unknown reference")
    return row[0]


def _turn(db, cid, tid):
    return json.loads(one(db, "SELECT body FROM turns WHERE cid=? AND id=?", cid, tid))


def _card(turn, pid):
    for c in turn["cards"]:
        if c["passage_id"] == pid:
            return c
    raise ValueError("Unknown citation")


def _purge(db):
    stamp = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    return db.execute("DELETE FROM traces WHERE created_at<?", (stamp,)).rowcount


def _reply(lang, cards, status):
    if status == "clarify":
        return (
            "Bạn muốn tìm đoạn nào? Cho mình thêm tên bài hoặc một vài từ bạn nhớ."
            if lang == "vi"
            else "Which passage did you have in mind? Could you add a title or a few remembered words?"
        )
    if status == "index_unavailable":
        return (
            "Mục lục này chưa sẵn sàng."
            if lang == "vi"
            else "This index is unavailable."
        )
    if not cards:
        return (
            "Mình chưa kiểm tra được đoạn nào. Bạn nhớ tên bài hoặc cụm từ nào khác không?"
            if lang == "vi"
            else "I couldn’t verify a passage. Do you remember another phrase or a title?"
        )
    if status == "passages_only":
        return "Các đoạn trích đã kiểm tra." if lang == "vi" else "Verified passages."
    return (
        "Khi đọc lại, cụm từ nào khiến bạn muốn xem kỹ hơn?"
        if lang == "vi"
        else "Which phrase draws your attention as you read this again?"
    )


def _elapsed(start):
    return round(1000 * (time.monotonic() - start), 2)


def _config(body):
    return {
        k: body[k]
        for k in (
            "lang",
            "profile",
            "include_english",
            "include_chinese",
            "passages_only",
            "work",
        )
    }


class Conversations:
    """Use the validated private SQLite connection, never a client-selected path."""

    def __init__(self, owner):
        self.owner = owner
        self.db = owner.memory._db
        self.fence = None
        with self.db() as db:
            db.executescript(SCHEMA)
            _purge(db)

    def protect_turn(self, tester):
        """A deletion or changed consent invalidates an in-flight generation."""
        with self.db() as db:
            if tester:
                key = "consent"
                if not self.accepted(db):
                    raise ValueError("Stale consent")
            else:
                key = "generation"
                db.execute(
                    "INSERT OR IGNORE INTO reader_settings VALUES(?,?)",
                    (key, pack(ident())),
                )
            self.fence = (
                key,
                one(db, "SELECT value FROM reader_settings WHERE name=?", key),
            )

    def guard(self, db):
        if (
            self.fence
            and not db.execute(
                "SELECT 1 FROM reader_settings WHERE name=? AND value=?", self.fence
            ).fetchone()
        ):
            raise ValueError("Closed account")

    def conversations(self, query=""):
        if query and not validated(query):
            raise ValueError("Invalid query")
        with self.db() as db:
            rows = db.execute(
                """SELECT c.id,c.title,c.updated_at,count(t.id) AS count
            FROM chats c JOIN turns t ON t.cid=c.id GROUP BY c.id
            HAVING max(instr(t.searchable,?))>0 ORDER BY c.updated_at DESC""",
                (evidence.fold(query.strip()),),
            )
            return {"conversations": [dict(r) for r in rows]}

    def conversation(self, conversation_id):
        with self.db() as db:
            title = one(db, "SELECT title FROM chats WHERE id=?", conversation_id)
            rows = db.execute(
                """SELECT t.body,x.id AS trace_id FROM turns t LEFT JOIN traces x ON t.id=x.turn_id
                                  WHERE cid=? ORDER BY t.rowid""",
                (conversation_id,),
            )
            turns = {
                t["turn_id"]: dict(t, trace_id=r["trace_id"], feedback=[])
                for r in rows
                if (t := json.loads(r["body"]))
            }
            for row in db.execute(
                """SELECT f.* FROM feedback f JOIN turns t ON f.turn_id=t.id WHERE t.cid=? ORDER BY f.rowid""",
                (conversation_id,),
            ):
                turns[row["turn_id"]]["feedback"].append(dict(row))
        return dict(id=conversation_id, title=title, turns=list(turns.values()))

    def delete(self, conversation_id):
        with self.db() as db:
            if (
                db.execute("DELETE FROM chats WHERE id=?", (conversation_id,)).rowcount
                != 1
            ):
                raise ValueError("Unknown conversation")
        return {"ok": True}

    def clear(self):
        with self.db() as db:
            db.execute("DELETE FROM chats")
            db.execute("DELETE FROM reflections")
            db.execute("DELETE FROM reader_settings")
        return {"ok": True}

    def consent(self, accept=None, version=None):
        with self.db() as db:
            if accept is not None:
                if accept and version != CONSENT:
                    raise ValueError("Wrong disclosure")
                db.execute(
                    "INSERT OR REPLACE INTO reader_settings VALUES('consent',?)",
                    (pack(dict(version=CONSENT, accepted=accept, at=now())),),
                )
            return {"consent": self.accepted(db)}

    @staticmethod
    def accepted(db):
        row = db.execute(
            "SELECT value FROM reader_settings WHERE name='consent'"
        ).fetchone()
        value = json.loads(row[0]) if row else {}
        return value.get("accepted") is True and value.get("version") == CONSENT

    def preferences(self, **updates):
        if updates.get("display_name") and not validated(updates["display_name"]):
            raise ValueError("Invalid display name")
        with self.db() as db:
            if updates:
                db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT value FROM reader_settings WHERE name='preferences'"
            ).fetchone()
            prefs = {**DEFAULTS, **(json.loads(row[0]) if row else {}), **updates}
            if updates:
                db.execute(
                    "INSERT OR REPLACE INTO reader_settings VALUES('preferences',?)",
                    (pack(prefs),),
                )
            return {"preferences": prefs}

    def reflections(self):
        with self.db() as db:
            return {
                "reflections": [
                    dict(row)
                    for row in db.execute(
                        "SELECT id,text,created_at FROM reflections ORDER BY rowid DESC"
                    )
                ]
            }

    def reflection(self, text, conversation_id=None, turn_id=None):
        if not validated(text) or bool(conversation_id) != bool(turn_id):
            raise ValueError("Invalid reflection")
        note = dict(id=ident(), text=text.strip(), created_at=now())
        with self.db() as db:
            if turn_id:
                _turn(db, conversation_id, turn_id)
            db.execute(
                "INSERT INTO reflections VALUES(?,?,?,?)", (*note.values(), turn_id)
            )
        return note

    def forget(self, id):
        with self.db() as db:
            if db.execute("DELETE FROM reflections WHERE id=?", (id,)).rowcount != 1:
                raise ValueError("Unknown reflection")
        return {"ok": True}

    def recall(self, query):
        terms = evidence.terms(query)
        ranked = []
        for note in self.reflections()["reflections"]:
            overlap = terms & evidence.terms(note["text"])
            if overlap:
                ranked.append((len(overlap), note))
        return [item for _, item in sorted(ranked, key=lambda pair: -pair[0])[:3]]

    def bookmark(self, conversation_id, turn_id, passage_id, save):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            _card(_turn(db, conversation_id, turn_id), passage_id)
            if save:
                db.execute(
                    "INSERT OR IGNORE INTO marks VALUES(?,?,?)",
                    (turn_id, passage_id, now()),
                )
            else:
                db.execute(
                    "DELETE FROM marks WHERE turn_id=? AND passage_id=?",
                    (turn_id, passage_id),
                )
        return {"ok": True}

    def bookmarks(self):
        with self.db() as db:
            rows = db.execute("""SELECT t.cid,t.id,m.created_at,t.body,m.passage_id FROM marks m
                          JOIN turns t ON t.id=m.turn_id ORDER BY m.created_at DESC""")
            return {
                "bookmarks": [
                    dict(
                        conversation_id=c,
                        turn_id=t,
                        created_at=s,
                        card=_card(json.loads(b), p),
                    )
                    for c, t, s, b, p in rows
                ]
            }

    def context(self, conversation_id, turn_id, passage_id):
        with self.db() as db:
            row = _turn(db, conversation_id, turn_id)
        return evidence.context(self.owner, _card(row, passage_id), row)

    def prior(self, cid, reply_to):
        if not cid:
            if reply_to:
                raise ValueError("Missing conversation")
            return None
        with self.db() as db:
            if reply_to:
                return _turn(db, cid, reply_to)
            return json.loads(
                one(
                    db,
                    "SELECT body FROM turns WHERE cid=? ORDER BY rowid DESC LIMIT 1",
                    cid,
                )
            )

    def branch(self, previous, config):
        prior = []
        with self.db() as db:
            while previous and len(prior) < 2:
                if any(
                    previous[k] != config[k]
                    for k in ("work", "lang", "profile", "include_chinese")
                ):
                    break
                prior.append(dict(reader=previous["user"], question=previous["answer"]))
                if not previous["reply_to"]:
                    break
                previous = _turn(db, previous["conversation_id"], previous["reply_to"])
        return prior[::-1]

    def trace(self, conversation_id, trace_id):
        with self.db() as db:
            _purge(db)
            return json.loads(
                one(
                    db,
                    """SELECT payload FROM traces x JOIN turns t ON t.id=x.turn_id
                         WHERE t.cid=? AND x.id=?""",
                    conversation_id,
                    trace_id,
                )
            )

    def remove(self, conversation_id, trace_id):
        with self.db() as db:
            if (
                db.execute(
                    "DELETE FROM traces WHERE id=? AND turn_id IN(SELECT id FROM turns WHERE cid=?)",
                    (trace_id, conversation_id),
                ).rowcount
                != 1
            ):
                raise ValueError("Unknown trace")
        return {"ok": True}

    def purge(self):
        with self.db() as db:
            return {"deleted": db.execute("DELETE FROM traces").rowcount}

    def replay(self, conversation_id, trace_id):
        trace = self.trace(conversation_id, trace_id)
        previous = self.prior(conversation_id, trace["turn_id"])
        return self.turn(
            previous["user"],
            conversation_id=conversation_id,
            reply_to=previous["turn_id"],
            replay_of=previous,
            **_config(previous),
        )

    def turn(
        self,
        text,
        lang="vi",
        conversation_id=None,
        reply_to=None,
        profile="legacy",
        work="auto",
        include_english=False,
        include_chinese=False,
        passages_only=False,
        feedback=None,
        replay_of=None,
        clarification_id=None,
        defer=False,
    ):
        if (
            not validated(text)
            or lang not in ("vi", "en")
            or profile not in evidence.PROFILES
        ):
            raise ValueError("Invalid turn")
        if clarification_id:
            raise ValueError("Use the local notebook")
        start = time.monotonic()
        user = text.strip()
        previous = self.prior(conversation_id, reply_to)
        cid = conversation_id or ident()
        tid, xid = ident(), ident()
        query = user
        action = "question"
        exclude = []
        correction = _CORRECTION.match(user)
        if replay_of:
            query = replay_of["query"]
            action = "replay"
            exclude = replay_of.get("excluded", [])
        elif previous and (feedback or correction or _UNCLEAR.fullmatch(user)):
            query = user[correction.end() :].strip() if correction else user
            action = "correction"
            if not feedback:
                feedback = dict(
                    id=ident(), flag="correction", text=user, passage_id=None
                )
            if feedback["passage_id"]:
                exclude = [feedback["passage_id"]]
            if _UNCLEAR.fullmatch(user) or not evidence.terms(query):
                action = "clarify"
        elif previous and _MORE.match(user):
            action = "followup"
            suffix = _MORE.sub("", user, count=1).strip()
            query = previous["query"]
            if evidence.terms(suffix):
                query = (query + " " + suffix)[:1500]
            exclude = [
                *previous.get("excluded", []),
                *(c["passage_id"] for c in previous["cards"]),
            ][-40:]
        elif previous and reply_to and previous.get("action") == "clarify":
            action = "refinement"
        elif (
            previous
            and reply_to
            and previous.get("query")
            and len(evidence.terms(user)) <= 2
        ):
            query = (previous["query"] + " " + user)[:1500]
            action = "refinement"
        elif previous and re.search(
            r"^(?:what about|how about|thế còn|vậy còn)\b", user, re.I
        ):
            action = "refinement"
            query = (
                previous["query"]
                + " "
                + re.sub(
                    r"^(?:what about|how about|thế còn|vậy còn)\s*",
                    "",
                    user,
                    flags=re.I,
                )
            )[:1500]
        scope = resolve_work(query, work)
        if (
            previous
            and action in {"followup", "refinement", "correction"}
            and work == "auto"
            and scope == "all"
        ):
            scope = previous["work"]
        config = dict(
            profile=profile,
            lang=lang,
            work=scope,
            passages_only=passages_only,
            include_chinese=include_chinese,
            include_english=include_english,
        )
        trace = dict(
            conversation_id=cid,
            turn_id=tid,
            trace_id=xid,
            config=dict(config, version=VERSION),
            candidates=[],
            errors=[],
            latencies={},
            citations=[],
            cards=[],
            retries=0,
        )
        cards = []
        status = "clarify" if action == "clarify" else "no_evidence"
        if status != "clarify":
            try:
                cards = evidence.choose(self.owner, query, config, trace, exclude)
                if cards:
                    status = "passages_only" if passages_only else "verified"
            except Exception:
                status = "index_unavailable"
                trace["errors"].append("index_unavailable")
        trace["latencies"]["retrieval_ms"] = _elapsed(start)
        if status == "verified" and defer:
            status = "pending"
        answer = _reply(lang, cards, "passages_only" if status == "pending" else status)
        trace["latencies"]["provider_ms"] = 0.0
        picked = []
        focus = None
        notes = self.recall(query)
        if cards and not passages_only and not defer:
            prior = self.branch(previous, config)
            started = time.monotonic()
            status, answer, picked, focus = reflect(
                self.owner, user, lang, cards, prior, notes, trace
            )
            trace["latencies"]["provider_ms"] = _elapsed(started)
            if not answer:
                answer = _reply(
                    lang, cards, "clarify" if status == "clarify" else "passages_only"
                )
        trace["focus_passage_id"] = focus
        stamp = now()
        for c in cards:
            trace["citations"].append(c["passage_id"])
            trace["cards"].append(
                {k: v for k, v in c.items() if k not in {"text", "title", "section"}}
            )
        trace.update(status=status, created_at=stamp)
        trace["latencies"]["total_ms"] = _elapsed(start)
        body = dict(
            **config,
            requested_work=work,
            conversation_id=cid,
            turn_id=tid,
            reply_to=previous["turn_id"] if previous else None,
            action=action,
            created_at=stamp,
            user=user,
            query=query,
            excluded=exclude,
            cards=cards,
            terms=picked,
            focus_passage_id=focus,
            answer=answer,
            status=status,
            retries=trace["retries"],
            suggestion=None,
            seconds=round(_elapsed(start) / 1000, 3),
        )
        searchable = evidence.fold(
            "\n".join([user, answer, *[c["title"] + " " + c["text"] for c in cards]])
        )
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            _purge(db)
            self.guard(db)
            if conversation_id:
                _turn(db, cid, body["reply_to"])
                db.execute("UPDATE chats SET updated_at=? WHERE id=?", (stamp, cid))
            else:
                db.execute(
                    "INSERT INTO chats VALUES(?,?,?)",
                    (cid, " ".join(user.split())[:90], stamp),
                )
            db.execute(
                "INSERT INTO turns VALUES(?,?,?,?,?)",
                (tid, cid, pack(body), searchable, stamp),
            )
            db.execute(
                "INSERT INTO traces VALUES(?,?,?,?)", (xid, tid, stamp, pack(trace))
            )
            if feedback:
                self._note(db, body["reply_to"], feedback, tid)
        return dict(body, trace_id=xid, feedback=[], reflections=notes)

    def continue_turn(self, conversation_id, turn_id):
        """Finish a pending turn only if the exact stored evidence and consent survived."""
        with self.db() as db:
            self.guard(db)
            old = one(
                db,
                "SELECT body FROM turns WHERE cid=? AND id=?",
                conversation_id,
                turn_id,
            )
            body = json.loads(old)
            if body["status"] != "pending":
                raise ValueError("Completed turn")
            trace = json.loads(
                one(db, "SELECT payload FROM traces WHERE turn_id=?", turn_id)
            )
        backend, opts = evidence._backend(self.owner, body["profile"])
        cards = body["cards"]
        if not cards or any(not evidence._card(c, backend, opts) for c in cards):
            raise ValueError("Stale evidence")
        previous = (
            self.prior(conversation_id, body["reply_to"]) if body["reply_to"] else None
        )
        prior = self.branch(previous, body)
        notes = self.recall(body["query"])
        started = time.monotonic()
        status, answer, picked, focus = reflect(
            self.owner, body["user"], body["lang"], cards, prior, notes, trace
        )
        timings = trace["latencies"]
        timings["provider_ms"] = _elapsed(started)
        timings["evidence_ready_ms"] = timings["total_ms"]
        timings["total_ms"] = round(
            timings["evidence_ready_ms"] + timings["provider_ms"], 2
        )
        if not answer:
            answer = _reply(
                body["lang"],
                cards,
                "clarify" if status == "clarify" else "passages_only",
            )
        body.update(
            answer=answer,
            terms=picked,
            focus_passage_id=focus,
            status=status,
            retries=trace["retries"],
            seconds=timings["total_ms"] / 1000,
        )
        trace.update(focus_passage_id=focus, status=status)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            self.guard(db)
            if (
                db.execute(
                    """UPDATE turns SET body=?,searchable=searchable||? WHERE cid=? AND id=? AND body=?""",
                    (
                        pack(body),
                        "\n" + evidence.fold(answer),
                        conversation_id,
                        turn_id,
                        old,
                    ),
                ).rowcount
                != 1
            ):
                raise ValueError("Concurrent turn change")
            if (
                db.execute(
                    "UPDATE traces SET payload=? WHERE turn_id=? AND id=?",
                    (pack(trace), turn_id, trace["trace_id"]),
                ).rowcount
                != 1
            ):
                raise ValueError("Missing trace")
            feedback = [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM feedback WHERE turn_id=? ORDER BY rowid", (turn_id,)
                )
            ]
        return dict(
            body,
            trace_id=trace["trace_id"],
            feedback=feedback,
            reflections=self.recall(body["query"]),
        )

    @staticmethod
    def _note(db, tid, note, result):
        db.execute(
            "INSERT INTO feedback VALUES(?,?,?,?,?,?,?)",
            (
                note["id"],
                tid,
                note["passage_id"],
                note["flag"],
                note["text"],
                now(),
                result,
            ),
        )

    def feedback(
        self,
        conversation_id,
        turn_id,
        flag,
        passage_id=None,
        text="",
        refine=False,
        defer=False,
    ):
        if text and not validated(text):
            raise ValueError("Invalid note")
        prior = self.prior(conversation_id, turn_id)
        if passage_id:
            _card(prior, passage_id)
        note = dict(id=ident(), passage_id=passage_id, flag=flag, text=text)
        response = None
        if refine:
            prompt = text or (
                "Không phải đoạn này" if prior["lang"] == "vi" else "Not this passage"
            )
            response = self.turn(
                prompt,
                conversation_id=conversation_id,
                reply_to=turn_id,
                feedback=note,
                defer=defer,
                **_config(prior),
            )
        else:
            with self.db() as db:
                self._note(db, turn_id, note, None)
        return dict(
            id=note["id"],
            turn=response,
            clarify=bool(response and response["status"] == "clarify"),
        )
