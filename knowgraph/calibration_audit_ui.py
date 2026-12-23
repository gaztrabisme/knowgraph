"""Offline read-only checks of the generated review, independent of the page builder."""

from collections import Counter
from contextlib import closing
import os
import re

from . import (
    annotations as ann,
    calibration_audit as audit,
    calibration_audit_packet as p,
    pilot_judge as local,
)
from .goose import local_only, MODEL
from .partner import home_dir, simplified
from .parallel_audit import require
from .sentence_audit_reader import _page


def visible_items(deck, report, records, ids, identity):
    require(
        deck.keys() == {"schema", "version", "priority", "items"}
        and deck["schema"] == "knowgraph.reading-check.v1",
        "Unexpected UI envelope",
    )
    body = {k: v for k, v in deck.items() if k != "version"}
    require(
        deck["version"] == ann._digest([identity, ann._digest(report), body]),
        "Outdated UI",
    )
    all_ids = [item["id"] for item in deck["items"]]
    require(
        len(all_ids) == 36
        and all_ids == sorted(ids, key=lambda key: ann._digest(["reading order", key]))
        and not set(all_ids) & records.keys(),
        "Leaked IDs or unexpected reading order",
    )
    selected = report["summary"]["triage"]
    expected = set(selected["held"] + selected["blind_spots"])
    require(
        deck["priority"] == [k for k in all_ids if ids[k] in expected],
        "Unexpected priority",
    )
    return expected


def inspect(home):
    root = home / "calibration"
    report = audit.verify_report(home)
    answers = report["items"]
    blind, records = audit.frozen(root)
    identity = ann._digest([audit.BLIND, p.SNAPSHOT, p.QUARANTINE, p.RUBRIC])
    ids = {ann._digest([identity, "human", key])[:16]: key for key in answers}
    # Replay the prior deck independently when the EN/VI page owns its old name.
    legacy = root / "review-vi-v1.html"
    raw = p.read(legacy if legacy.exists() else root / "review-vi.html")
    require(
        p.digest(raw)
        == "36f629e148304d72bfc0fd396129944c38c4c2bbc2e82260ae7b1d11ae483938",
        "Legacy review changed",
    )
    deck = _page(raw)
    expected = visible_items(deck, report, records, ids, identity)
    recovered, _ = p.rec.recoveries(home)
    counts = Counter()
    jobs = {}
    with closing(p.checked_db(home)) as db:
        for row in deck["items"]:
            require(
                row.keys() == {"id", "reader", "sides"} and len(row["sides"]) == 2,
                "Unexpected review fields",
            )
            key = ids[row["id"]]
            item = records[key]
            order = sorted(("a", "b"), key=lambda x: item[x]["lang"] != "vi")
            endpoints = {item[k]["unit_id"] for k in order}
            readable = {item[k]["lang"] for k in order} == {"vi", "en"}
            for code, side in zip(order, row["sides"], strict=True):
                original = side["original"]
                require(
                    original == dict(item[code], text=blind[key][code]),
                    "Changed original",
                )
                mode = side["mode"]
                counts[mode] += 1
                if original["lang"] == "vi":
                    require(
                        mode == "native" and side.keys() == {"mode", "original"},
                        "Replaced native words",
                    )
                elif mode == "witness":
                    witness = side["witness"]
                    require(
                        side.keys() == {"mode", "original", "witness"}
                        and witness["lang"] == "vi"
                        and witness["work_id"] == original["work_id"]
                        and witness["unit_id"] not in endpoints
                        and simplified(witness["text"]),
                        "Unverified witness",
                    )
                    endpoints.add(witness["unit_id"])
                    p._source(
                        db,
                        {k: v for k, v in witness.items() if k != "text"},
                        witness["text"],
                        set(),
                        recovered,
                    )
                    matches = db.execute(
                        "select target_id,relation from edges where unit_id=? and target_lang='vi'",
                        (original["unit_id"],),
                    ).fetchall()
                    require(
                        [tuple(x) for x in matches] == [(witness["unit_id"], "1:1")],
                        "Indirect witness",
                    )
                else:
                    require(
                        (
                            mode == "machine"
                            and side.keys() == {"mode", "original", "aid"}
                        )
                        or (
                            mode == "unavailable"
                            and side.keys() == {"mode", "original"}
                        ),
                        "Changed aid",
                    )
                    if mode == "unavailable":
                        readable = False
                    job = original["lang"], original["text"]
                    jobs[ann._digest(job)] = (job, side.get("aid"))
            require(row["reader"] is readable, "Wrong eligibility")
            counts["reader"] += int(readable)
    verify_jobs(root / "aids", jobs)
    return dict(
        review_sha256=p.digest(raw), public=len(ids), priority=len(expected), **counts
    )


def verify_jobs(folder, jobs):
    from .calibration_review_aids import body, CONTROL

    def read_batch(keys, controlled=False):
        # Recreate request metadata locally without any transport or generation.
        pairs = ([CONTROL[0]] if controlled else []) + [jobs[k][0] for k in keys]
        digest = ann._digest(body(pairs))
        path = folder / (digest + ".json")
        row = local._read(path)
        require(
            row["model"] == MODEL
            and row["request_sha256"] == digest
            and row["enforcement"] == "json_schema"
            and row["warnings"] == []
            and len(row["translations"]) == len(pairs),
            "Reading-aid provenance",
        )
        return row["translations"]

    ordered = sorted(jobs)
    for i in range(0, len(jobs), 4):
        names = ordered[i : i + 4]
        for k, t in zip(names, read_batch(names), strict=True):
            if not t and len(names) > 1:
                (t,) = read_batch([k])
            if not t:
                c, t = read_batch([k], True)
                require(c and "ghế" in c.casefold(), "Control failure")
            require(
                t == jobs[k][1]
                and (not t or (not re.search(r"[\u3400-\u9fff]", t) and simplified(t))),
                "Unverified aid",
            )


if __name__ == "__main__":
    local_only()
    os.umask(0o077)
    home = home_dir()
    result = inspect(home)
    audit.lock(
        home / "calibration/audit" / ("ui-" + result["review_sha256"] + ".json"),
        ann._bytes(result),
    )
    print(result)
