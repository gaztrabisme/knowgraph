"""Local display adapter for checked Vietnamese excerpts, without model judgments."""

from copy import deepcopy
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit


def require(condition):
    if not condition:
        raise ValueError("Inconsistent Vietnamese source evidence")


def _source(record):
    locator = {
        k: record[k]
        for k in (
            "work_id",
            "edition",
            "chapter_id",
            "source_sha256",
            "start_offset",
            "end_offset",
            "url",
            "provenance",
            "proxy_recorded",
            "archive_sha256",
        )
    }
    for field in ("text", "work_id", "edition", "chapter_id", "url"):
        require(type(record[field]) is str and record[field].strip())
    url = urlsplit(locator["url"])
    require(
        url.scheme == "https"
        and url.netloc in {"vi.falundafa.org", "media.falundafa.org", "vn.minghui.org"}
    )
    prefix = "minghui" if url.hostname == "vn.minghui.org" else "official"
    require(
        locator["provenance"] in {prefix + "_archive_exact", prefix + "_url_registry"}
    )
    require(
        type(locator["proxy_recorded"]) is bool
        and re.fullmatch("[a-f0-9]{64}", locator["source_sha256"])
        and re.fullmatch("[a-f0-9]{64}", locator["archive_sha256"])
    )
    locator["source_kind"] = record.get("source_kind", "registry")
    require(
        locator["source_kind"] == "registry"
        or (
            locator["source_kind"] == "archive"
            and locator["provenance"].endswith("_archive_exact")
        )
    )
    start, end = locator["start_offset"], locator["end_offset"]
    require(
        type(start) is int
        and type(end) is int
        and 0 <= start < end
        and end - start == len(record["text"])
    )
    require(
        record["lang"] == "vi"
        and not re.search(
            r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af\u202a-\u202e\u2066-\u2069\x00-\x08\x0b-\x1f]",
            record["text"],
        )
    )
    return locator


def assemble(aid, origins, checked, context=None):
    """Join by the fixed deck order and verify both sides of every replacement."""
    page = deepcopy(aid)
    context = {} if context is None else context
    require(not set(checked).intersection(context))
    seen = set()
    for i, card in enumerate(page["cards"]):
        for j, entry in enumerate(card["passages"]):
            token = entry["id"]
            base = origins[token]
            require(base["text"] == entry.get("original_text", entry["text"]))
            require(
                all(
                    base[k] == entry[k]
                    for k in ("lang", "work_id", "chapter_id", "edition")
                )
            )
            require(token not in seen)
            seen.add(token)
            key = f"p{i}_{j}"
            native = base["lang"] == "vi"
            if key not in checked and key not in context:
                require(not native)
                entry["basis"] = "machine"
                continue
            row = checked.get(key) or context[key]
            require(
                row["original_sha256"] == base["source_sha256"]
                and row["original_start_offset"] == base["start_offset"]
                and row["original_end_offset"] == base["end_offset"]
            )
            locator = _source(row)
            if not native:
                require(
                    (row["relation"] == "same_work")
                    == (row["work_id"] == base["work_id"])
                )
            if key in context:
                require(
                    not native
                    and row["reviewed"] == "context"
                    and row["relation"] == "same_work"
                    and row.get("decision")
                    in {"partial", "invalid", "pending", "uncertain"}
                )
                entry["basis"] = "machine"
                entry["context"] = {"text": row["text"], "locator": locator}
                continue
            if native:
                require(row["reviewed"] == "original" and row["text"] == base["text"])
                require(
                    all(
                        base[k] == row[k]
                        for k in (
                            "source_sha256",
                            "start_offset",
                            "end_offset",
                            "work_id",
                            "chapter_id",
                            "edition",
                        )
                    )
                )
                entry["basis"] = "native"
            else:
                require(
                    row["reviewed"] == "model_match"
                    and row.get("decision") == "same"
                    and row["relation"] in {"same_work", "related_work"}
                )
                entry["basis"] = (
                    "matched" if row["relation"] == "same_work" else "variant"
                )
                entry["text"] = row["text"]
            entry["locator"] = locator
    expected = {
        f"p{i}_{j}"
        for i, c in enumerate(page["cards"])
        for j in range(len(c["passages"]))
    }
    require(set(checked) | set(context) <= expected and seen == origins.keys())
    page["sources_sha256"] = sha256(
        json.dumps(
            page, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    return page


def checked_view(home, aid, spans, lookup):
    from .alignment_check import load_snapshot

    selected = {p["passage_id"]: p for p in spans}
    origins = {token: selected[p] for token, (_, p) in lookup.items()}
    checked, context, _ = load_snapshot(home)
    return assemble(aid, origins, checked, context)


def grouped_views(export, deck):
    """Keep carried-over grades and different displayed texts in distinct groups."""
    require(
        export["view"] == "vi-sources"
        and export["sources_sha256"] == deck["sources_sha256"]
        and export["vietnamese_sha256"] == deck["vietnamese_sha256"]
    )
    expected = {p["id"]: p for card in deck["cards"] for p in card["passages"]}
    evidence = export["evidence"]
    require(type(evidence) is dict and evidence.keys() == expected.keys())
    groups = {}
    for key, mode in evidence.items():
        row = expected[key]
        require(
            type(mode) is str
            and (
                mode in ("original", "vi", row["basis"])
                or (mode == "machine_context" and "context" in row)
            )
        )
        groups.setdefault(mode, []).append(key)
    return groups
