"""Analyze bounded owner feedback privately. No publication or model changes."""

from collections import Counter
import json

from . import study_evidence as evidence
from .conversations import Conversations, _config, pack
from .partner import Partner

MAX_REPLAYS = 4
MAX_TRACES = 50
CATEGORIES = {
    "missing": "missing",
    "context": "context",
    "segmentation": "segmentation",
    "irrelevant": "ranking",
    "ranking": "ranking",
    "wrong_source": "alignment",
    "alignment": "alignment",
    "correction": "intent",
    "intent": "intent",
    "response": "response",
    "quality": "quality",
    "helpful": "helpful",
}


def _compare(owner, original, revised, flag, rejected):
    # The application ledger retains inputs. Keep only a comparison of evidence
    # identities here so deleting the source conversation erases the whole case.
    target = revised or original
    old = [c["passage_id"] for c in original["cards"]]
    corrected = [c["passage_id"] for c in revised["cards"]] if revised else []
    try:
        fresh = evidence.choose(
            owner,
            target["query"],
            _config(target),
            {"errors": [], "candidates": [], "config": {}},
            target.get("excluded", []),
        )
    except Exception:
        return None
    current = [c["passage_id"] for c in fresh]
    state = dict(
        flag=flag,
        category=CATEGORIES.get(flag, "quality"),
        original=old,
        corrected=corrected,
        replay=current,
        prior_status=original["status"],
        profile=target["profile"],
        corrected_reproduced=corrected == current if revised else None,
        flagged_recurred=rejected in current if rejected else None,
    )
    if not current:
        tip = "Review missing coverage or ask for a narrower title."
    elif rejected and rejected in current:
        tip = "Review the recurring flagged citation against its neighboring passages."
    elif revised and current != corrected:
        tip = "Check citation drift on the corrected wording before changing retrieval."
    elif state["category"] in {"context", "segmentation"}:
        tip = "Inspect whether the adjacent paragraphs resolve the missing context."
    elif state["category"] == "alignment":
        tip = (
            "Check both source intervals and their language relationship before reuse."
        )
    elif state["category"] == "response":
        tip = "Review the returned question for wording, relevance and attribution."
    elif state["category"] == "ranking":
        tip = "Compare rank order and coverage before selecting a retrieval change."
    else:
        tip = "Compare the original and corrected evidence before accepting this regression case."
    return state, tip


def review(memory, root, *, owner=None, tester=False):
    """At most four unreplayed cases per invocation. Queue only metadata, never truth."""
    if not hasattr(memory, "_db"):
        return {}
    owner = owner or Partner(root.parent, memory=memory)
    ledger = Conversations(owner)
    if tester:
        ledger.protect_turn(True)
    with ledger.db() as db:
        ledger.guard(db)
        counts = Counter()
        for (raw,) in db.execute(
            "SELECT payload FROM traces ORDER BY rowid DESC LIMIT ?", (MAX_TRACES,)
        ):
            trace = json.loads(raw)
            errors = set(trace["errors"])
            if trace["status"] not in ("passages_only", "verified"):
                errors.add(trace["status"])
            counts.update(errors)
        rows = db.execute(
            """SELECT f.id,t.body,r.body,f.flag,f.passage_id
            FROM feedback f JOIN turns t ON f.turn_id=t.id
            LEFT JOIN turns r ON f.result_id=r.id
            LEFT JOIN regression q ON q.feedback_id=f.id
            WHERE q.feedback_id IS NULL AND f.flag<>'helpful'
            ORDER BY f.rowid LIMIT ?""",
            (MAX_REPLAYS,),
        ).fetchall()
    added = held = 0
    for key, first, updated, flag, rejected in rows:
        if tester:
            with ledger.db() as db:
                ledger.guard(db)
        output = _compare(
            owner,
            json.loads(first),
            json.loads(updated) if updated else None,
            flag,
            rejected,
        )
        if output is None:
            held += 1
            continue
        observed, proposal = output
        with ledger.db() as db:
            db.execute("BEGIN IMMEDIATE")
            ledger.guard(db)
            added += db.execute(
                """INSERT OR IGNORE INTO regression
                 SELECT id,?,?,NULL FROM feedback WHERE id=?""",
                (pack(observed), proposal, key),
            ).rowcount
    if tester:
        with ledger.db() as db:
            ledger.guard(db)
    return dict(failures=dict(counts), proposed=added, held=held)


def proposals(memory):
    with memory._db() as db:
        return pending(db)


def pending(db):
    rows = db.execute("""SELECT f.id,t.cid,f.turn_id,q.proposal,q.observed FROM regression q
            JOIN feedback f ON q.feedback_id=f.id JOIN turns t ON t.id=f.turn_id
            WHERE q.reviewed IS NULL ORDER BY f.rowid DESC LIMIT 100""")
    return [
        dict(
            id=key,
            conversation_id=cid,
            turn_id=turn,
            proposal=tip,
            observed=json.loads(raw),
        )
        for key, cid, turn, tip, raw in rows
    ]


def decide(memory, key, approve, *, tester=False):
    if type(approve) is not bool:
        return False
    with memory._db() as db:
        db.execute("BEGIN IMMEDIATE")
        if tester and not Conversations.accepted(db):
            raise ValueError("No current consent")
        return (
            db.execute(
                "UPDATE regression SET reviewed=? WHERE feedback_id=? AND reviewed IS NULL",
                (int(approve), key),
            ).rowcount
            == 1
        )
