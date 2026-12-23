"""Local debrief policy. A provider may select exact terms but never write the displayed reply."""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import secrets
import time

from . import goose

STUDY = "study_partner"
FIELDS = (
    "passage_id",
    "collection",
    "lang",
    "work_id",
    "chapter_id",
    "edition",
    "text",
    "source_sha256",
    "start_offset",
    "end_offset",
)
LANGUAGES = ("vi", "en", "zh-Hans")
WORK_CHOICES = ("auto", "all", "zhuan-falun")


def home_dir():
    return (
        Path(os.environ.get("KNOWGRAPH_HOME", "~/Documents/Study/knowgraph-data"))
        .expanduser()
        .resolve()
    )


@lru_cache(maxsize=1)
def _converter():
    from opencc import OpenCC

    return OpenCC("t2s")


def simplified(value):
    return (
        not re.search(r"[\u3400-\u9fff]", value) or _converter().convert(value) == value
    )


def validated(text):
    return (
        isinstance(text, str)
        and 0 < len(text.strip()) <= 1500
        and simplified(text)
        and not re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", text)
    )


def gate_a(hit, read):
    """Recheck identity, edition, offsets, revision and the entire verbatim excerpt."""
    if (
        not isinstance(hit, dict)
        or hit.get("lang") not in LANGUAGES
        or hit.get("collection") != STUDY
    ):
        return None
    pid = hit.get("passage_id")
    if not isinstance(pid, str) or not re.fullmatch(r"[\w.:-]{1,400}", pid):
        return None
    src = read(pid, collection=STUDY)
    if not isinstance(src, dict) or any(
        f not in hit or f not in src or hit[f] != src[f] for f in FIELDS
    ):
        return None
    text = src["text"]
    if (
        any(
            row.get("derived")
            or row.get("review_required")
            or row.get("verified", True) is not True
            for row in (src, hit)
        )
        or not isinstance(text, str)
        or not text.strip()
        or not all(
            validated(src.get(f))
            for f in ("passage_id", "work_id", "chapter_id", "edition", "source_sha256")
        )
        or not re.fullmatch("[a-f0-9]{64}", src["source_sha256"])
        or type(src["start_offset"]) is not int
        or src["start_offset"] < 0
        or type(src["end_offset"]) is not int
        or src["end_offset"] - src["start_offset"] != len(text)
        or not simplified(text)
        or re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", text)
    ):
        return None
    card = {k: src[k] for k in FIELDS}
    if validated(src.get("title")):
        card["title"] = src["title"]
    return card


_FILLER = set(
    """
the or in that these those is on it are here were was at for an can to of from what why how do does
did I my me this about as or and which should where you word term text passage read again find
compare revisit quote with for explain regarding please a meaning
tôi bạn mình một cho câu trong nào có là ở và gì về muốn với đang không lại khi đó như thì ra để
từ đoạn được những các này nghĩa thế hiểu sao tìm đọc chữ trích sánh so vì
""".casefold().split()
)


def grounded(query, text):
    """Require literal content evidence even if the vector search always returns a hit."""
    query = re.sub(r"zhuan falun|chuyển pháp luân|转法轮", " ", query.casefold())
    terms = (
        set(re.findall(r"[^\W_]+", re.sub(r"[\u3400-\u9fff]", " ", query))) - _FILLER
    )
    han = set(re.findall(r"[\u3400-\u9fff]+", query))
    words = set(re.findall(r"[^\W_]+", text.casefold()))
    if han:
        return all(token in text for token in han)
    return bool(terms and len(terms & words) * 3 > 2 * len(terms))


def resolve_work(query, work):
    """Resolve only this turn's primary search, without rewriting the reader's text."""
    if work not in WORK_CHOICES:
        raise ValueError("Invalid search scope")
    if work == "auto":
        return (
            "zhuan-falun"
            if re.search(r"zhuan falun|chuyển pháp luân|转法轮", query, re.I)
            else "all"
        )
    return work


def evidence(query, lang, retrieval, *, work="auto"):
    # Keep each lookup independent. Section membership never asserts a translation.
    def hits(language, work=None):
        for hit in retrieval.search(
            query, collection=STUDY, top_k=5, language=language, work=work
        ):
            row = gate_a(hit, retrieval.read_chunk)
            if row and row["lang"] == language and (not work or row["work_id"] == work):
                yield row

    scope = resolve_work(query, work)
    primary_work = None if scope == "all" else scope
    languages = ["zh-Hans", lang] if re.search(r"[\u3400-\u9fff]", query) else [lang]
    primary = next(
        (
            row
            for language in languages
            for row in hits(language, primary_work)
            if grounded(query, row["text"])
        ),
        None,
    )
    if primary is None:
        return []
    cards = [primary]
    for language in ("zh-Hans", lang, "en" if lang == "vi" else "vi"):
        if language == primary["lang"]:
            continue
        other = next(
            (
                x
                for x in hits(language, primary["work_id"])
                if x["chapter_id"] == primary["chapter_id"]
            ),
            None,
        )
        if other:
            cards.append(other)
    return cards


def gate_b(choice, zh, lang):
    """Finite rendering language. No generated descriptions, doctrinal conclusions or raw claims."""
    if (
        type(choice) is not dict
        or set(choice) != {"focus", "first", "second"}
        or not all(type(x) is str for x in choice.values())
    ):
        return None
    focus, first, second = choice["focus"], choice["first"], choice["second"]
    if focus not in {"contrast", "word", "context"} or not first:
        return None
    if (focus == "contrast") != bool(second):
        return None
    if second and first == second:
        return None
    for term in (first, second):
        if term and (
            not re.fullmatch(r"[\u3400-\u9fff]{1,6}", term)
            or term not in zh
            or not simplified(term)
        ):
            return None
    if second:
        text = (
            f"Khi đọc cả câu, bạn thấy “{first}” và “{second}” liên hệ với nhau thế nào?"
            if lang == "vi"
            else f"When you read the whole sentence, how do “{first}” and “{second}” relate to each other?"
        )
    elif focus == "context":
        text = (
            f"Những chữ xung quanh “{first}” gợi cho bạn sắc thái nào?"
            if lang == "vi"
            else f"What shades of meaning do you notice in the words around “{first}”?"
        )
    else:
        text = (
            f"Khi đọc lại “{first}” trong câu này, bạn muốn diễn đạt từ ấy bằng tiếng Việt thế nào?"
            if lang == "vi"
            else f"How would you put “{first}” into English in this sentence?"
        )
    return text, [term for term in (first, second) if term]


def _approved_notes(home):
    path = home / "personal/state/harness/partner-memory.md"
    if (
        path.is_symlink()
        or path.resolve() != path
        or not path.is_file()
        or path.stat().st_size > 8192
    ):
        return ""
    text = path.read_text(encoding="utf-8")
    if (
        len(text.splitlines()) > 149
        or not simplified(text)
        or re.search(
            r"[\x00-\x08\x0b-\x1f\x7f-\x9f<>\[\]\x60]|://|www\.|\b[a-z]+\.[a-z]{2,}\b",
            text,
            re.I,
        )
    ):
        return ""
    return text.strip()


def _fallback(lang, found):
    if found:
        return (
            "Mình chỉ có thể đưa ra những đoạn trích đã kiểm tra."
            if lang == "vi"
            else "I can only offer the verified passages here."
        )
    return (
        "Mình chưa tìm được đoạn trích có thể kiểm tra."
        if lang == "vi"
        else "I couldn’t verify a passage for this question."
    )


class Partner:
    def __init__(
        self, home=None, *, memory=None, retrieval=None, select=None, session_id=None
    ):
        self.home = home or home_dir()
        if memory is None:
            from .memory import Memory

            memory = Memory(self.home / "personal")
        if retrieval is None:
            from . import retrieval
        self.memory = memory
        self.retrieval = retrieval
        self.select = select or goose.select
        self.session = session_id or secrets.token_hex(16)
        self.previous = []

    def turn(
        self,
        user,
        lang="vi",
        clarification_id=None,
        *,
        passages_only=False,
        work="auto",
    ):
        if lang not in ("vi", "en") or not validated(user) or work not in WORK_CHOICES:
            raise ValueError("Invalid input")
        user = user.strip()
        pending = None
        if clarification_id:
            pending = next(
                (q for q in self.memory.questions() if q["id"] == clarification_id),
                None,
            )
            if not pending or not validated(pending["text"]):
                raise ValueError("Question is no longer open")
        else:
            pending = next(
                (q for q in self.memory.questions(user) if validated(q["text"])), None
            )
        started = time.monotonic()
        query = user if not clarification_id else pending["text"] + "\n" + user
        scope = resolve_work(query, work)
        cards = evidence(query, lang, self.retrieval, work=scope)
        zh = next((row["text"] for row in cards if row["lang"] == "zh-Hans"), "")
        reply, terms = _fallback(lang, bool(cards)), []
        reason = "no_chinese" if cards else "no_evidence"
        attempts = 0
        if zh and passages_only:
            reason = "passages_only"
        elif zh:
            prompt = {
                "language": lang,
                "approved_preferences": _approved_notes(self.home),
                "prior": [
                    entry
                    for previous_scope, entry in self.previous
                    if previous_scope == scope
                ],
                "reader": user,
                "passage": cards[0]["text"][:2500],
                "zh": zh[:2500],
            }
            if pending:
                prompt["pending_question"] = pending["text"]
            for attempt in range(3):
                attempts += 1
                try:
                    choice = self.select(
                        self.home, json.dumps(prompt, ensure_ascii=False)
                    )
                    checked = gate_b(choice, prompt["zh"], lang)
                except Exception:
                    reason = "provider_unavailable"
                    break
                if checked:
                    reply, terms = checked
                    reason = "verified"
                    break
                if isinstance(choice, dict) and choice.get("focus") == "abstain":
                    reason = "abstained"
                    break
                reason = "invalid_choice"
                prompt["retry"] = (
                    f"Attempt {attempt + 2}. Select exact words, otherwise abstain."
                )
        elapsed = round(time.monotonic() - started, 3)
        ids = [card["passage_id"] for card in cards]
        self.memory.record(
            self.session, user, reply, ids, clarification_id=clarification_id
        )
        self.previous = (
            self.previous + [(scope, {"reader": user, "question": reply})]
        )[-2:]
        self._metrics(reason, attempts, elapsed)
        return {
            "answer": reply,
            "work": scope,
            "requested_work": work,
            "cards": cards,
            "terms": terms,
            "status": reason,
            "suggestion": {"id": pending["id"], "text": pending["text"]}
            if pending and not clarification_id
            else None,
            "retries": max(0, attempts - 1),
            "seconds": elapsed,
        }

    def consolidate(self):
        from .dream import run

        return run(root=self.home / "personal")

    def decide(self, proposal_id, approve):
        from .dream import decide

        return decide(self.home / "personal", proposal_id, approve)

    def _metrics(self, reason, attempts, elapsed):
        metrics = self.home / "metrics"
        metrics.mkdir(mode=0o700, parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW
        with os.fdopen(os.open(metrics / "turns.jsonl", flags, 0o600), "a") as log:
            print(
                json.dumps(
                    {
                        "at": datetime.now(timezone.utc).isoformat(),
                        "session": self.session,
                        "status": reason,
                        "attempts": attempts,
                        "seconds": elapsed,
                    }
                ),
                file=log,
            )
