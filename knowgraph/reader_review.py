"""Owner-only review of current, consenting tester workspaces. No shared projections."""

from collections import Counter
import json

from .conversations import Conversations, _purge
from .memory import Memory
from .regression import pending, CATEGORIES


def _insights(counts):
    return [{"flag": k, "count": n} for k, n in counts.most_common()]


def review(root, valid_id, requested=None):
    base = root / "readers/tester"
    readers = []
    totals = Counter()
    readers_by_category = Counter()
    recurring = Counter()
    if requested and not valid_id.fullmatch(requested):
        raise ValueError("Unknown reader")
    if base.is_dir() and base.resolve() == base:
        for folder in sorted(base.iterdir()):
            if (
                not valid_id.fullmatch(folder.name)
                or requested
                and folder.name != requested
            ):
                continue
            directory = folder / "personal"
            if (
                directory.resolve() != directory
                or not (directory / "memory.sqlite").is_file()
            ):
                continue
            with Memory(directory)._db() as db:
                # Recheck consent and read all linked objects in one private snapshot.
                db.execute("BEGIN IMMEDIATE")
                if not db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='reader_settings'"
                ).fetchone() or not Conversations.accepted(db):
                    continue
                _purge(db)
                settings = {
                    k: json.loads(v)
                    for k, v in db.execute("SELECT name,value FROM reader_settings")
                }
                from .conversations import DEFAULTS

                prefs = {**DEFAULTS, **settings.get("preferences", {})}
                counts = Counter(
                    dict(db.execute("SELECT flag,count(*) FROM feedback GROUP BY flag"))
                )
                totals.update(counts)
                categories = Counter()
                for flag, count in counts.items():
                    categories[CATEGORIES.get(flag, "quality")] += count
                recurring.update(categories)
                readers_by_category.update(categories.keys())
                n, stamp = db.execute(
                    "SELECT count(*),max(created_at) FROM turns"
                ).fetchone()
                reader = dict(
                    id=folder.name,
                    preferences=prefs,
                    turns=n,
                    updated_at=stamp or settings["consent"]["at"],
                    feedback=sum(counts.values()),
                    reflections=db.execute(
                        "SELECT count(*) FROM reflections"
                    ).fetchone()[0],
                    consent=settings["consent"],
                    insights=_insights(counts),
                )
                if not requested:
                    readers.append(reader)
                    continue
                chats = {
                    r["id"]: dict(r, turns=[])
                    for r in db.execute("SELECT * FROM chats ORDER BY updated_at DESC")
                }
                turns = {}
                for body, payload in db.execute("""SELECT t.body,x.payload FROM turns t
                                                LEFT JOIN traces x ON t.id=x.turn_id ORDER BY t.rowid"""):
                    trace = json.loads(payload) if payload else None
                    t = dict(
                        json.loads(body),
                        trace=trace,
                        trace_id=trace["trace_id"] if trace else None,
                        feedback=[],
                    )
                    chats[t["conversation_id"]]["turns"].append(t)
                    turns[t["turn_id"]] = t
                for row in db.execute("SELECT * FROM feedback ORDER BY rowid"):
                    turns[row["turn_id"]]["feedback"].append(dict(row))
                bookmarks = []
                for tid, pid, at in db.execute(
                    "SELECT turn_id,passage_id,created_at FROM marks ORDER BY created_at DESC"
                ):
                    t = turns[tid]
                    card = next(c for c in t["cards"] if c["passage_id"] == pid)
                    bookmarks.append(
                        dict(
                            turn_id=tid,
                            conversation_id=t["conversation_id"],
                            card=card,
                            created_at=at,
                        )
                    )
                notes = [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,text,created_at FROM reflections ORDER BY rowid DESC"
                    )
                ]
                return dict(
                    reader,
                    conversations=list(chats.values()),
                    bookmarks=bookmarks,
                    reflections=notes,
                    cases=pending(db),
                )
    if requested:
        raise ValueError("No current consent")
    return dict(
        readers=readers,
        insights=_insights(totals),
        recurring=[
            dict(category=k, count=v, readers=readers_by_category[k])
            for k, v in recurring.most_common()
            if readers_by_category[k] > 1
        ],
    )
