"""Apply a checked source selection to a finite set of reader questions."""

import json
import re
import time
from . import goose
from .partner import gate_b, simplified
from .study_evidence import terms, fold


def _options(cards, user):
    """Numbers point to short, contiguous literal phrases, never to a reader note."""
    anchors = terms(user)
    options = []
    for i, card in enumerate(cards, 1):
        text = card["text"][:850]
        if card["lang"] == "zh-Hans":
            choices = [
                v
                for v in sorted(anchors)
                if re.fullmatch(r"[\u3400-\u9fff]{1,6}", v) and v in text
            ]
        else:
            words = list(re.finditer(r"\b[^\W\d_]+\b", text))
            candidates = {}
            for j, w in enumerate(words):
                if not terms(w[0]):
                    continue
                for stop in range(j, min(len(words), j + 4)):
                    phrase = text[w.start() : words[stop].end()]
                    if len(phrase) > 60 or not re.fullmatch(
                        r"[^\W\d_]+(?: [^\W\d_]+){0,3}", phrase
                    ):
                        break
                    if not terms(words[stop][0]):
                        continue
                    keys = terms(phrase)
                    candidates[phrase] = (
                        fold(phrase) in fold(user),
                        len(keys & anchors),
                        -abs(stop - j - 1),
                    )
            choices = []
            for value in sorted(candidates, key=candidates.get, reverse=True):
                if not any(
                    fold(value) in fold(t) or fold(t) in fold(value) for t in choices
                ):
                    choices.append(value)
                if len(choices) == 4:
                    break
        for value in choices[:4]:
            options.append(dict(option=len(options) + 1, card=i, phrase=value))
    return options


def selected(choice, options):
    if (
        not isinstance(choice, dict)
        or set(choice) != {"option", "focus"}
        or type(choice["option"]) is not int
    ):
        return None
    n = choice["option"]
    if n < 0 or n > len(options):
        return None
    entry = options[n - 1] if n else {"card": 0, "phrase": ""}
    return dict(
        card=entry["card"], first=entry["phrase"], second="", focus=choice["focus"]
    )


def _choice(choice, cards, lang, history):
    if type(choice) is not dict or set(choice) != {"card", "focus", "first", "second"}:
        return None
    idx, focus, a, b = (choice[k] for k in ("card", "focus", "first", "second"))
    if type(idx) is not int or not all(type(v) is str for v in (focus, a, b)):
        return None
    if focus in {"clarify", "abstain"}:
        return (focus, "", [], None) if not idx and not a and not b else None
    if not 1 <= idx <= len(cards) or focus not in (
        "word",
        "contrast",
        "context",
        "revisit",
    ):
        return None
    card = cards[idx - 1]
    text = card["text"][:850]
    if not a or bool(b) != (focus == "contrast") or b and a.casefold() == b.casefold():
        return None
    if card["lang"] == "zh-Hans":
        result = gate_b(dict(focus=focus, first=a, second=b), text, lang)
        if not result:
            return None
        return ("verified", *result, card["passage_id"])
    for t in (a, b):
        if not t:
            continue
        if (
            len(t) > 60
            or not simplified(t)
            or not re.fullmatch(r"[^\W\d_]+(?: [^\W\d_]+){0,4}", t)
            or not re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", text)
        ):
            return None
    if focus == "revisit" and not history:
        focus = "context"
    if lang == "vi":
        questions = dict(
            word=f"Bạn sẽ diễn đạt “{a}” bằng lời của mình thế nào?",
            contrast=f"Khi đọc cả đoạn, bạn thấy “{a}” và “{b}” liên hệ với nhau thế nào?",
            context=f"Khi đọc cả câu có “{a}”, bạn chú ý thêm chi tiết nào?",
            revisit=f"Đọc lại “{a}”, bạn muốn giữ hay sửa điều gì trong suy nghĩ trước đó?",
        )
    else:
        questions = dict(
            word=f"How would you put “{a}” in your own words?",
            contrast=f"How do “{a}” and “{b}” relate to each other in this passage?",
            context=f"When you read the full sentence containing “{a}”, what else catches your attention?",
            revisit=f"Reading “{a}” again, what would you keep or change in your earlier thought?",
        )
    return ("verified", questions[focus], [t for t in (a, b) if t], card["passage_id"])


def reflect(owner, user, lang, cards, prior, reflections, trace):
    """The only durable fields from a model answer are checked phrases and source ID."""
    prompt = dict(
        contract=goose.CONVERSATION,
        language=lang,
        reader=user,
        options=_options(cards, user),
        prior=[
            dict(reader=p["reader"][:320], question=p["question"][:220]) for p in prior
        ],
        notes=[n["text"][:240] for n in reflections],
        passages=[
            {"card": i, "lang": row["lang"], "text": row["text"][:850]}
            for i, row in enumerate(cards, 1)
        ],
    )
    trace["config"].update(
        provider="goose-acp", model=goose.MODEL, contract=goose.CONVERSATION
    )
    deadline = time.monotonic() + 22
    for attempt in range(3):
        trace["retries"] = attempt
        measure = {}
        try:
            opts = {}
            if owner.select is goose.select:
                opts = dict(deadline=deadline, measure=measure)
                trace.setdefault("provider", []).append(measure)
            choice = owner.select(
                owner.home, json.dumps(prompt, ensure_ascii=False), **opts
            )
            if opts or isinstance(choice, dict) and "option" in choice:
                choice = selected(choice, prompt["options"])
        except BlockingIOError:
            trace["errors"].append("provider_busy")
            return "provider_busy", "", [], None
        except Exception:
            code = (
                "provider_timeout"
                if measure.get("timed_out") or time.monotonic() >= deadline
                else "provider_unavailable"
            )
            trace["errors"].append(code)
            return code, "", [], None
        reply = _choice(choice, cards, lang, bool(prior or reflections))
        if reply:
            return reply
        trace["errors"].append("invalid_choice")
        prompt["retry"] = (
            f"Attempt {attempt + 2}. Choose a numbered option or use 0 and abstain."
        )
    return "invalid_choice", "", [], None
