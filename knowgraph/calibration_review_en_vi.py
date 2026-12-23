"""Private side-by-side review of the twelve original English–Vietnamese pairs."""

from collections import Counter
from pathlib import Path
import json
import re
from urllib.parse import urlsplit

from . import calibration_review_aids as evidence
from . import parallel_reader as pages
from . import pilot_review
from .annotations import _digest
from .calibration_review_aids import need

OLD_SHA = "36f629e148304d72bfc0fd396129944c38c4c2bbc2e82260ae7b1d11ae483938"
LEGACY = "review-vi-v1.html"
NAMES = ("review-en-vi.html", "review-vi.html")
SCHEMA = "knowgraph.en-vi-context.v2"
OPTIONS = {"F", "P", "D", "U", "later"}
SIDES = ("en", "vi")
HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")


def _text(value):
    need(type(value) is str and value.strip() and not HAN.search(value))
    return value


def _paragraph(span):
    if span is None:
        return None
    out = {k: span[k] for k in ("text", "start_offset", "end_offset", "kind")}
    a, b = out["start_offset"], out["end_offset"]
    need(type(a) is type(b) is int and 0 <= a < b)
    need(len(_text(out["text"])) == b - a)
    _text(out["kind"])
    return out


def project(source, context):
    result = {}
    for k in evidence.LOCATOR:
        if k == "url" and source[k] is None and not source["recovered"]:
            result[k] = context[k]
            continue
        need(type(context[k]) is type(source[k]) and context[k] == source[k])
        result[k] = source[k]
    need(source["lang"] in SIDES)
    result.update(title=_text(context["title"]), section=_text(context["section"]))
    result["section_basis"] = context["section_basis"]
    need(result["section_basis"] in {"chapter", "standalone"})
    for key in ("before", "focus", "after"):
        result[key] = _paragraph(context[key])
    focus = result["focus"]
    need(focus is not None)
    if result["before"]:
        need(result["before"]["end_offset"] <= focus["start_offset"])
    if result["after"]:
        need(result["after"]["start_offset"] >= focus["end_offset"])
    start, end = context["clip_start"], context["clip_end"]
    need(type(start) is type(end) is int and 0 <= start < end <= len(focus["text"]))
    need(
        focus["start_offset"] + start == source["start_offset"]
        and focus["start_offset"] + end == source["end_offset"]
    )
    need(focus["text"][start:end] == _text(source["text"]))
    result.update(clip_start=start, clip_end=end)
    if context.get("turn") in {"question", "answer", "verse", "prose"}:
        result["turn"] = context["turn"]
    result.update(
        {
            k: context[k]
            for k in (
                "paragraph_basis",
                "archive_sha256",
                "archive_route",
                "index_url",
                "omitted_note_markers",
            )
        }
    )
    for address in (result["url"], result["index_url"]):
        url = urlsplit(_text(address))
        need(
            url.scheme == "https"
            and url.netloc
            in {
                "en.falundafa.org",
                "vi.falundafa.org",
                "en.minghui.org",
                "vn.minghui.org",
            }
        )
    need(re.fullmatch("[0-9a-f]{64}", result["archive_sha256"]))
    need(result["paragraph_basis"] in {"publisher_html", "recovered_markdown"})
    need(
        type(result["omitted_note_markers"]) is int
        and result["omitted_note_markers"] >= 0
    )
    need(not HAN.search(pilot_review._json(result)))
    return result


def deck_for(manifest, public, context, report, prior):
    desired = {k: v for k, v in public.items() if {s["lang"] for s in v} == set(SIDES)}
    need(len(desired) == 12 and desired.keys() == context.keys())
    identity = _digest(
        [
            manifest[k]
            for k in (
                "blind_sha256",
                "snapshot_sha256",
                "quarantine_sha256",
                "rubric_sha256",
            )
        ]
    )
    alias = {k: _digest([identity, "human", k])[:16] for k in desired}
    triage = report["summary"]["triage"]
    selected = {alias[k] for k in triage["held"] + triage["blind_spots"] if k in alias}
    order = sorted(alias.values(), key=lambda k: _digest(["reading order", k]))
    need(order == [r["id"] for r in prior["items"] if r["reader"]])
    priority = [k for k in order if k in selected]
    need(
        priority == [k for k in prior["priority"] if k in order] and len(priority) == 2
    )
    items = {}
    for k, pair in desired.items():
        sides = {
            s["lang"]: project(s, context[k][side])
            for side, s in zip(("a", "b"), pair, strict=True)
        }
        items[alias[k]] = dict(id=alias[k], sides=[sides[lang] for lang in SIDES])
    result = dict(schema=SCHEMA, items=[items[key] for key in order], priority=priority)
    result["version"] = _digest([identity, result])
    return result


def packet(home, prior):
    from .calibration_audit import verify_report
    from .calibration_context import load_context

    report = verify_report(home)
    manifest, public = evidence.basic(home)
    need(all(manifest[k] == report[k] for k in ("blind_sha256", "rubric_sha256")))
    return deck_for(manifest, public, load_context(home=home), report, prior)


def render(deck):
    return pages.render(
        Path(__file__).with_name("calibration_review_en_vi.html").read_text(), deck
    )


def validate(obj, deck):
    need(type(obj) is dict and set(obj) == {"schema", "version", "answers"})
    need(obj["schema"] == SCHEMA and obj["version"] == deck["version"])
    rows = obj["answers"]
    valid = {item["id"] for item in deck["items"]}
    need(type(rows) is list and len(rows) <= len(valid))
    counts = Counter()
    for row in rows:
        need(type(row) is dict and set(row) == {"id", "value"})
        key = row["id"]
        code = row["value"]
        need(
            type(key) is str and key in valid and type(code) is str and code in OPTIONS
        )
        valid.remove(key)
        counts["skipped" if code == "later" else "reviewed"] += 1
    return dict(checked=len(rows), **counts)


def run(home, download=None):
    root = pages.private(home / "calibration")
    old = root / LEGACY
    path = root / NAMES[-1]
    raw = evidence.read(old if old.exists() else path)
    need(evidence.digest(raw) == OLD_SHA)
    prior = json.loads(
        raw.decode().split('id="data">', 1)[1].split("</script>", 1)[0],
        object_pairs_hook=pilot_review._unique,
    )
    deck = packet(home, prior)
    page = render(deck)
    content = page.encode()
    if download is not None:
        f = download.expanduser().absolute()
        need(f.resolve() == f and f.is_file() and f.stat().st_size <= 65536)
        need(all(evidence.read(root / n) == content for n in NAMES))
        return validate(
            json.loads(f.read_text(), object_pairs_hook=pilot_review._unique), deck
        )
    # Never overwrite an unknown export, template revision or earlier application.
    for n in NAMES:
        dest = root / n
        need(not dest.is_symlink())
        if dest.exists():
            previous = evidence.read(dest)
            need(previous == content or (dest == path and previous == raw))
    if not old.exists():
        need(not old.is_symlink())
        pages._publish(old, raw.decode())
    need(evidence.read(old) == raw)
    for n in NAMES:
        pages._publish(root / n, page)
        need(evidence.read(root / n) == content)
    return dict(
        priority=len(deck["priority"]),
        available=len(deck["items"]),
        sha256=evidence.digest(content),
        version=deck["version"][:12],
    )
