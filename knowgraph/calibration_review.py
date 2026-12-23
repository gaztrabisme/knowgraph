"""Build a voluntary, blinded local review. No labels or decisions are published."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

from . import calibration_review_aids as aids
from . import parallel_reader as pages
from . import pilot_judge as cache
from . import pilot_review as ui
from .annotations import _digest
from .goose import local_only
from .partner import home_dir
from .calibration_review_aids import need

SCHEMA = "knowgraph.reading-check.v1"
OWNER = "reader"
EXPERT = "bilingual"
OPTIONS = {
    OWNER: {"meaning", "detail", "unclear", "clear", "later"},
    EXPERT: {"F", "P", "D", "U", "later"},
}
LANGS = {"vi", "en", "zh-Hans"}


def evidence(span):
    return {k: span[k] for k in (*aids.LOCATOR, "text")}


def display_side(source, choice, translations):
    row = dict(original=evidence(source), mode=choice["mode"])
    if choice["mode"] == "native":
        need(source["lang"] == "vi")
    elif choice["mode"] == "witness":
        witness = choice["span"]
        need(
            witness["lang"] == "vi"
            and source["lang"] != "vi"
            and witness["work_id"] == source["work_id"]
        )
        row["witness"] = evidence(witness)
    else:
        need(choice["mode"] == "machine" and source["lang"] != "vi")
        translation = translations[choice["key"]]
        if translation:
            need(aids.safe(translation, source["text"]))
            row["aid"] = translation
        else:
            row["mode"] = "unavailable"
    return row


def build_deck(manifest, public, choices, translations, report):
    need(
        len(public) == 36 and public.keys() == choices.keys() == report["items"].keys()
    )
    for k in ("blind_sha256", "rubric_sha256"):
        need(report[k] == manifest[k])
    identity = _digest(
        [
            manifest["blind_sha256"],
            manifest["snapshot_sha256"],
            manifest["quarantine_sha256"],
            manifest["rubric_sha256"],
        ]
    )
    groups = {}
    rows = []
    for old, pair in public.items():
        key = _digest([identity, "human", old])[:16]
        need(key not in manifest["items"])
        outcome = report["items"][old]
        need(
            outcome["status"] in {"full", "partial", "different", "held"}
            and not outcome.get("control")
        )
        bodies = [
            display_side(source, helper, translations)
            for source, helper in zip(pair, choices[old], strict=True)
        ]
        languages = {s["original"]["lang"] for s in bodies}
        need(len(languages) == 2 and languages <= LANGS)
        # Keep the original Vietnamese member first when present. The remaining order
        # is independent of model preferences and contains no case or control ID.
        bodies.sort(key=lambda s: s["original"]["lang"] != "vi")
        for body in bodies:
            if body["mode"] == "witness":
                need(
                    all(
                        body["witness"]["unit_id"] != s["original"]["unit_id"]
                        for s in bodies
                    )
                )
        ready = languages == {"en", "vi"} and all(
            s["mode"] != "unavailable" for s in bodies
        )
        rows.append(dict(id=key, sides=bodies, reader=ready))
        groups.setdefault(tuple(sorted(languages)), []).append(
            (key, outcome["status"] == "held")
        )
    need(
        len(groups) == 3
        and all(len(g) == 12 for g in groups.values())
        and len({r["id"] for r in rows}) == 36
    )
    priority = []
    for group in groups.values():
        held = [k for k, is_held in group if is_held]
        sample = [k for k, is_held in group if not is_held]
        sample.sort(key=lambda k: _digest(["spot", k]))
        priority.extend(held + sample[:1])
    rows.sort(key=lambda r: _digest(["reading order", r["id"]]))
    selected = [r["id"] for r in rows if r["id"] in priority]
    if "summary" in report:
        checked = report["summary"]["triage"]
        requested = checked["held"] + checked["blind_spots"]
        need(
            sorted(selected)
            == sorted(_digest([identity, "human", k])[:16] for k in requested)
        )
    result = dict(schema=SCHEMA, items=rows, priority=selected)
    result["version"] = _digest([identity, _digest(report), result])
    return result


def validate(export, deck):
    need(type(export) is dict and set(export) == {"schema", "version", "answers"})
    need(export["schema"] == SCHEMA and export["version"] == deck["version"])
    answers = export["answers"]
    known = {r["id"]: r for r in deck["items"]}
    seen = set()
    counts = Counter()
    need(type(answers) is list and len(answers) <= len(known) * 2)
    for answer in answers:
        need(
            type(answer) is dict and set(answer) == {"id", "role", "value", "originals"}
        )
        token, role, code, originals = (
            answer[k] for k in ("id", "role", "value", "originals")
        )
        need(
            type(token) is str
            and token in known
            and type(role) is str
            and role in OPTIONS
        )
        need((role, token) not in seen and type(code) is str and code in OPTIONS[role])
        need(originals is (role == EXPERT and code != "later"))
        if role == OWNER:
            need(known[token]["reader"])
        seen.add((role, token))
        counts["skipped" if code == "later" else role] += 1
    return dict(checked=len(answers), **counts)


def packet(home):
    from .calibration_audit import verify_report

    report = verify_report(home)
    need("triage" in report["summary"])
    manifest, public, choices, jobs = aids.inputs(home)
    root = home / "calibration/aids"
    setup = cache._read(root / "setup.json")
    need(
        setup["model"] == cache.MODELS["qwen4"]
        and setup["blind_sha256"] == manifest["blind_sha256"]
        and setup["conditions"]["workers"] == 1
    )
    translations = aids.translations(root, jobs)
    return build_deck(manifest, public, choices, translations, report)


def render(deck):
    return pages.render(
        Path(__file__).with_name("calibration_review.html").read_text(), deck
    )


def run(home, download=None):
    directory = pages.private(home / "calibration")
    deck = packet(home)
    path = directory / "review-vi-v1.html"
    if download is not None:
        f = download.expanduser().absolute()
        need(f.resolve() == f and f.is_file() and f.stat().st_size <= 65536)
        need(aids.read(path) == render(deck).encode())
        return validate(json.loads(f.read_text(), object_pairs_hook=ui._unique), deck)
    if path.exists():
        need(aids.read(path) == render(deck).encode())
    else:
        pages._publish(path, render(deck))
    need(aids.read(path) == render(deck).encode())
    return dict(
        expert_priority=len(deck["priority"]),
        reader_priority=sum(
            r["reader"] and r["id"] in deck["priority"] for r in deck["items"]
        ),
        public=len(deck["items"]),
        aids=dict(Counter(s["mode"] for r in deck["items"] for s in r["sides"])),
    )


def main():
    from . import calibration_review_en_vi

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--legacy", action="store_true", help="Use the archived v1 page and answers"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--prepare-aids",
        action="store_true",
        help="Generate independent Vietnamese reading aids with local oMLX",
    )
    mode.add_argument(
        "--validate",
        type=Path,
        help="Check a saved partial export offline without making judgments",
    )
    args = parser.parse_args()
    os.umask(0o077)
    local_only()
    if not args.prepare_aids:
        sys.addaudithook(ui._offline)
    handler = run if args.legacy else calibration_review_en_vi.run
    try:
        summary = (
            aids.generate(home_dir())
            if args.prepare_aids
            else handler(home_dir(), args.validate)
        )
    except Exception as exc:
        if os.environ.get("KNOWGRAPH_SAFE_DIAGNOSTIC") == "1":
            import traceback

            print(
                type(exc).__name__,
                [
                    (f.f_code.co_name, n)
                    for f, n in traceback.walk_tb(exc.__traceback__)
                ],
                file=sys.stderr,
            )
        raise SystemExit(
            "Unable to verify calibration evidence, local model or saved answers."
        ) from None
    print(ui._json(summary))


if __name__ == "__main__":
    main()
