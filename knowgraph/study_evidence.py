"""Checked per-turn retrieval and direct, provisional sentence context."""

from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import re
import unicodedata

from .partner import FIELDS, STUDY, gate_a, simplified, validated, _FILLER

PROFILES = ("hybrid", "structure", "legacy")
_ZERO = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_NOISE = _FILLER | set(
    """again another show more tell see also there other for related something passages
give please section sections quotes quotation lecture lectures discussing reading regarding find contains
spoken talking remember mentions mention might looking like think meant source chapter says explain
phrase phrases describe describes describing discuss detail revisit help notice
đâu còn thêm khác giảng bài xem tìm nhớ đoạn đọc liên quan nhắc nói tới đến hãy đang giúp muốn chỉ nữa
tài liệu phải ý chưa nghĩ cần đúng vậy nằm câu chỗ giảng cụm giúp luyện""".split()
) - {"luyện"}


def fold(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFD", text.casefold())
        if not unicodedata.combining(c)
    ).replace("đ", "d")


def terms(query):
    query = re.sub(r"zhuan falun|chuyển pháp luân|转法轮", " ", query.casefold())
    return {fold(t) for t in re.findall(r"[^\W_]+", query) if t not in _NOISE}


def relevant(query, card):
    anchors = terms(query)
    words = set(re.findall(r"[^\W_]+", fold(card["text"])))
    located = words | set(
        re.findall(
            r"[^\W_]+", fold(card.get("title", "") + " " + card.get("section", ""))
        )
    )
    if card["lang"] == "zh-Hans":
        return bool(anchors) and all(t in card["text"] for t in anchors)
    return bool(anchors & located and len(anchors & located) * 3 > 2 * len(anchors))


@lru_cache(maxsize=1)
def _titles():
    from .parallel_corpus import REGISTRY_SHA256, DATA

    raw = (DATA / "philosophy/works.json").read_bytes()
    if sha256(raw).hexdigest() != REGISTRY_SHA256:
        return {}
    return {w["work_id"]: w["titles"] for w in json.loads(raw)["works"]}


@lru_cache(maxsize=300)
def labels(work, chapter, lang):
    if not re.fullmatch("[a-z0-9_-]+", work) or lang not in ("vi", "en", "zh-Hans"):
        return {}
    from .parallel_corpus import DATA

    value = {}
    try:
        title = _titles().get(work, {}).get(lang)
        if validated(title):
            value["title"] = title
        path = DATA / "chunks/philosophy" / f"{work}.{lang}.json"
        if path.is_file() and not path.is_symlink():
            raw = json.loads(path.read_bytes())
            sections = {
                x["metadata"]["section_title"]
                for x in raw["children"]
                if x["metadata"]["section_key"] == chapter
            }
            if len(sections) == 1 and validated(section := sections.pop()):
                value["section"] = section
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return value


def source_home(owner):
    return (
        Path(os.environ.get("KNOWGRAPH_CONTEXT_HOME", owner.home))
        .expanduser()
        .resolve()
    )


def available(owner):
    try:
        from . import contextual

        return contextual.available(home=source_home(owner))
    except (ImportError, ValueError, OSError):
        return False


def _backend(owner, profile):
    if profile == "legacy":
        # The baseline mirror uses the original passage IDs without acquiring
        # Qdrant's single-process embedded writer lock.
        from . import retrieval

        if owner.retrieval is not retrieval or not available(owner):
            return owner.retrieval, {}
        profile = "baseline"
    elif profile not in PROFILES:
        raise ValueError("Unknown profile")
    from . import contextual

    return contextual, {"profile": profile, "home": source_home(owner)}


def _card(hit, backend, opts):
    card = gate_a(hit, lambda pid, **kw: backend.read_chunk(pid, **kw, **opts))
    if card:
        names = labels(card["work_id"], card["chapter_id"], card["lang"])
        for name in ("title", "section"):
            if name in names:
                card[name] = names[name]
        card.setdefault("title", card["work_id"])
        card.setdefault("section", card["chapter_id"])
    return card


def _distinct(card, prior):
    for other in prior:
        if fold(" ".join(other["text"].split())) == fold(
            " ".join(card["text"].split())
        ):
            return False
        if other["source_sha256"] == card["source_sha256"] and min(
            card["end_offset"], other["end_offset"]
        ) > max(card["start_offset"], other["start_offset"]):
            return False
    return True


def choose(owner, query, config, trace, exclude):
    backend, opts = _backend(owner, config["profile"])
    from .store import REVISION

    trace["config"]["embedding_revision"] = REVISION
    if opts:
        from .contextual_index import ROOT_SHA

        trace["config"].update(index_revision=ROOT_SHA, arm=opts["profile"])
    else:
        trace["config"]["arm"] = "legacy"
    language = config["lang"]
    if config["include_chinese"] and re.search(r"[\u3400-\u9fff]", query):
        language = "zh-Hans"
    work = None if config["work"] == "all" else config["work"]
    cards = []
    found = backend.search(
        query, collection=STUDY, top_k=18, language=language, work=work, **opts
    )
    for rank, hit in enumerate(found[:18], 1):
        card = _card(hit, backend, opts)
        if not card or card["lang"] != language or work and card["work_id"] != work:
            trace["errors"].append("rejected_candidate")
            continue
        pid = card["passage_id"]
        reason = (
            "excluded"
            if pid in exclude
            else "weak_anchor"
            if not relevant(query, card)
            else "overlap"
            if not _distinct(card, cards)
            else "limit"
            if len(cards) >= 4
            else "selected"
        )
        score = hit.get("rerank_score", hit.get("score"))
        trace["candidates"].append(
            dict(
                rank=rank,
                passage_id=pid,
                lang=language,
                score=float(score)
                if isinstance(score, (int, float)) and isfinite(score)
                else None,
                selected=reason == "selected",
                reason=reason,
            )
        )
        if reason == "selected":
            cards.append(card)
    return cards


def _same(row, card):
    return all(
        row.get(k) == card[k]
        for k in ("work_id", "lang", "chapter_id", "edition", "source_sha256")
    )


def _span(row):
    if not isinstance(row, dict):
        return None
    text = row.get("text")
    if (
        not isinstance(text, str)
        or not text.strip()
        or not simplified(text)
        or _ZERO.search(text)
        or not all(
            validated(row.get(k))
            for k in ("work_id", "chapter_id", "edition", "source_sha256")
        )
        or row.get("lang") not in ("en", "vi", "zh-Hans")
        or row.get("derived")
        or row.get("review_required")
        or not re.fullmatch("[a-f0-9]{64}", row["source_sha256"])
        or type(row.get("start_offset")) is not int
        or row["start_offset"] < 0
        or type(row.get("end_offset")) is not int
        or row["end_offset"] - row["start_offset"] != len(text)
    ):
        return None
    keys = (*FIELDS, "unit_id", "parent_id")
    out = {
        k: row[k]
        for k in keys
        if k in row
        and (not isinstance(row[k], str) or k == "text" or validated(row[k]))
    }
    out.update(labels(row["work_id"], row["chapter_id"], row["lang"]))
    out.setdefault("title", out["work_id"])
    out.setdefault("section", out["chapter_id"])
    return out


def _parallels(units, source, languages):
    rows = []
    seen = set()
    for item in units:
        src = item["source"]
        if not _same(src, source) or not _span(src):
            continue
        left = max(src["start_offset"], source["start_offset"])
        right = min(src["end_offset"], source["end_offset"])
        clip = source["text"][
            left - source["start_offset"] : right - source["start_offset"]
        ]
        if (
            left >= right
            or clip
            != src["text"][left - src["start_offset"] : right - src["start_offset"]]
        ):
            continue
        for language, slot in item["slots"].items():
            if (
                language not in languages
                or slot["status"] not in ("partial", "proposed")
                or slot.get("certified") is not False
            ):
                continue
            for target, edge in zip(slot["targets"], slot["evidence"], strict=True):
                tid = target["unit_id"]
                if (
                    edge["unit_id"] != src["unit_id"]
                    or edge["target_id"] != tid
                    or target["lang"] != language
                    or tid in seen
                    or target["work_id"] != src["work_id"]
                    and not slot["cross_work"]
                ):
                    continue
                out = _span(target)
                if out:
                    out.update(
                        confirmed=False,
                        status=slot["status"],
                        relation=edge["relation"],
                        cross_work=slot["cross_work"],
                        source_unit_id=src["unit_id"],
                        source_start=left,
                        source_end=right,
                    )
                    rows.append(out)
                    seen.add(tid)
    return rows[:48]


def context(owner, stored, config):
    """Only a previously served card can be expanded. Re-read the exact edition first."""
    backend, opts = _backend(owner, config["profile"])
    source = _card(stored, backend, opts)
    if not source:
        raise ValueError("Stale citation")
    pid = source["passage_id"]
    result = dict(
        source=source, before=None, after=None, parent=None, group=None, parallels=[]
    )
    group = None
    languages = set()
    if config["include_english"]:
        languages.add("en")
    if config["include_chinese"]:
        languages.add("zh-Hans")
    if source["lang"] != "vi":
        languages.add("vi")
    if opts and opts["profile"] != "baseline":
        info = backend.context(pid, collection=STUDY, **opts)
        if not info or any(info["source"].get(k) != source[k] for k in FIELDS):
            raise ValueError("Changed source")
        for k in ("before", "after"):
            neighbor = info.get(k)
            if neighbor and _same(neighbor, source):
                result[k] = _card(neighbor, backend, opts)
        parent = _span(info.get("parent"))
        if parent and _same(parent, source):
            offset = source["start_offset"] - parent["start_offset"]
            if (
                offset >= 0
                and parent["text"][offset : offset + len(source["text"])]
                == source["text"]
            ):
                result["parent"] = parent
        units = info.get("units", [])
        group = info.get("group")
    else:
        if hasattr(backend, "get_chapter"):
            chapter = [
                p
                for p in backend.get_chapter(
                    source["work_id"], source["chapter_id"], collection=STUDY, **opts
                )
                if _same(p, source)
            ]
            for i, p in enumerate(chapter):
                if p["passage_id"] == pid:
                    for key, j in (("before", i - 1), ("after", i + 1)):
                        if 0 <= j < len(chapter):
                            result[key] = _card(chapter[j], backend, opts)
                    break
        units = []
        if opts:
            group = backend.group(pid, collection=STUDY, **opts)
        if languages and (source_home(owner) / "sentences/alignment.sqlite").is_file():
            from .sentence_align import lookup

            units = (lookup(pid, home=source_home(owner)) or {}).get("units", [])
    expanded = _span(group)
    if (
        expanded
        and _same(expanded, source)
        and group.get("verified") is True
        and group.get("group_kind") in ("qa", "verse")
    ):
        offset = source["start_offset"] - expanded["start_offset"]
        if (
            offset >= 0
            and len(expanded["text"]) > len(source["text"])
            and expanded["text"][offset : offset + len(source["text"])]
            == source["text"]
        ):
            result["group"] = dict(expanded, group_kind=group["group_kind"])
            keys = ("question_start", "question_end", "answer_start", "answer_end")
            if group["group_kind"] == "qa" and all(
                type(group.get(k)) is int for k in keys
            ):
                a, b, c, d = (group[k] for k in keys)
                if expanded["start_offset"] <= a < b <= c < d <= expanded["end_offset"]:
                    result["group"].update({k: group[k] for k in keys})
    result["parallels"] = _parallels(units, source, languages)
    return result
