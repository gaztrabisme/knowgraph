"""Unlinked cross-work title leads for separate review. No inferred passage links."""

from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

from .parallel_corpus import (
    DATA,
    _root,
    _inputs,
    _index,
    database,
    _check,
    _offline,
    _publish,
)

# Editorial title matches on the fixed registry. The independently numbered
# English and Simplified Chinese sections need not have the same position.
LEADS = (
    ("xii", 1, 1, "thu-do-my-quoc-2012"),
    ("xii", 2, 3, "do-thi-new-york-nam-2013"),
    ("xii", 3, 4, "mien-tay-my-quoc-nam-2013"),
    ("xii", 4, 5, "ngay-phap-luan-dai-phap-the-gioi"),
    ("xiii", 1, 1, "san-francisco-2014"),
    ("xiii", 2, 3, "new-york-2015"),
    ("xiii", 3, 4, "mien-tay-my-quoc-2015"),
    ("xiv", 1, 2, "new-york-2016"),
    ("xiv", 2, 4, "ky-niem-25-nam-dai-phap-hong-truyen"),
    ("xv", 1, 1, "washington-dc-nam-2018"),
    ("xv", 2, 3, "tan-duong-nhan-va-dai-ky-nguyen-nam-2018"),
    ("xv", None, 4, "new-york-2019"),
    ("xv", None, 5, "day-hoc-mua-co-dien-trung-quoc-o-dai-hoc-phi-thien"),
)


def catalogue(home):
    stamp = _inputs(home)
    reg = json.loads((DATA / "philosophy/works.json").read_bytes())
    standalone = {
        r["work_id"]: r["languages"]["vi"]
        for r in reg["works"]
        if set(r["languages"]) == {"vi"}
    }
    with database(_index(home)) as con:
        chapters = con.execute(
            "select work_id,lang,chapter_id,min(title),count(*) from passages where lang in ('en','zh-Hans') group by work_id,lang,chapter_id"
        ).fetchall()
    output = []
    for volume, eng, hans, suffix in LEADS:
        wid = f"collected-fa-teachings-vol-{volume}"
        (target,) = [k for k in standalone if k.endswith(suffix)]
        for lang, num in (("en", eng), ("zh-Hans", hans)):
            if num is None:
                continue
            (record,) = [
                r
                for r in chapters
                if r[:2] == (wid, lang) and r[2].endswith(f"-s{num:02d}")
            ]
            output.append(
                dict(
                    work_id=wid,
                    source_lang=lang,
                    chapter_id=record[2],
                    title_sha256=sha256(record[3].encode()).hexdigest(),
                    chapter_rows=record[4],
                    target_lang="vi",
                    candidate_work_id=target,
                    target_status=standalone[target]["status"],
                    reason="title_review",
                    certified=False,
                )
            )
    _check(stamp == _inputs(home))
    return dict(inputs=stamp, leads=output)


def main():
    sys.addaudithook(_offline)
    os.umask(0o077)
    home = _root(None)
    rows = catalogue(home)
    folder = home / "alignment"
    _check(
        folder.is_dir()
        and folder.resolve() == folder
        and folder.stat().st_mode & 0o077 == 0
    )
    with tempfile.TemporaryDirectory(dir=folder) as stage:
        file = Path(stage) / "alias-candidates.json"
        file.write_text(json.dumps(rows, sort_keys=True, separators=(",", ":")))
        _publish(file, folder / file.name)
        print(
            sha256(file.read_bytes()).hexdigest(),
            Counter(r["target_status"] for r in rows["leads"]),
        )


if __name__ == "__main__":
    main()
