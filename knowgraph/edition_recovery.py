"""Offline recovery of missing editions from pinned local source records."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import io
import zipfile
import unicodedata
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .alignment import ARCHIVE, PLAN, STAGED
from .annotations import SOURCE
from .ingest import REGISTRY_SHA256
from .partner import home_dir, simplified
from .pilot_review import _offline, _json, _unique
from .parallel_reader import private

MAY = Path.home() / "Documents/Study/Falun"
SHEET = "f445250d50485f3eca7b1cd3cb4907c26edd8b2a194cf52d79be71e0f0a3fcc0"
QUEUE = "4cbd316ba06a4eb15ca252b6952c2c76e7115db7614389cd6f56d45afe6f6b2c"
BASE = "232c4d727da7d53eb531826486959f057cef1dee69cfade936ad85595efd1afc"
POEMS = "655799c62d980c62ab0c32655f4f42a2499e81e3033922db99f228c3a6cef3dc"
ARTICLE = "c61c3cec6d0d7146312ffbbbcbef6b2860ddbbb5b1630d3cd494a37700504a41"
# The standalone URL in the registry was a navigation shell. It is never
# treated as the source of a body found in a different publication.
DIGEST = "dfa7af4e1a16d6fa2caa82d6bfdf740912e6538d2652bec5a22d18aa05423eb4"


def require(condition):
    if not condition:
        raise ValueError("Recovery proof mismatch")


def digest(data):
    return sha256(data).hexdigest()


def checked(path, expected):
    require(
        path.resolve() == path
        and path.is_file()
        and path.stat().st_size <= 128 * 1024**2
    )
    raw = path.read_bytes()
    require(digest(raw) == expected)
    return raw


def key(s):
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFC", s.casefold())).strip()


def vi(text):
    require(
        len(text) >= 80 and simplified(text) and re.search("[ăâđêơôưạ-ỹ]", text, re.I)
    )
    require(not re.search(r"(?i)https?://|[\x00-\x08\x0b-\x1f\ufffd]|<[/!a-z]", text))
    require(len(re.findall(r"[\u3400-\u9fff]", text)) <= len(text) // 1000)
    return text


def writing(raw, title, url, year):
    trusted(url)
    front, body = raw.decode().split("---", 2)[1:]
    require(
        f'source_url: "{url}"' in front.splitlines()
        and any(
            key(line[8:]) == key(title)
            for line in front.splitlines()
            if line.startswith("title: ")
        )
        and "language: vi" in front.splitlines()
        and "category: jingwen" in front.splitlines()
        and "crawled_at: 2026-05-04" in front.splitlines()
    )
    lines = [s.strip() for s in body.splitlines() if s.strip()]
    require(len(lines) >= 11 and key(lines[0]) == key(title))
    (end,) = [i for i, s in enumerate(lines) if re.fullmatch(r"[●• ]{15,}", s)]
    require(
        re.search("dịch|Minh Huệ", " ".join(lines[end + 1 : end + 6]), re.I)
        and any("http" in s for s in lines[end + 2 :])
    )
    mode = "signed"
    left = 6
    if key(lines[left]) != key(title):
        # Bilingual verse has a phonetic transcription, then a literal gloss
        # and sometimes an additional verse rendering. Keep the gloss alone.
        (left,) = [
            i + 1
            for i, s in enumerate(lines[:end])
            if s.lower().endswith("nghĩa:") and len(s) <= 15
        ]
        require(key(lines[left]) == key(title))
        end = next(
            (
                i
                for i in range(left + 1, end)
                if "thơ" in lines[i].lower()
                and lines[i].endswith(":")
                and len(lines[i]) < 16
            ),
            end,
        )
        mode = "meaning"
    selected = lines[left:end]
    require(len(selected) >= 4)

    def signed(s):
        return "hồng chí" in s.casefold() or s.casefold() == "sư phụ"

    if signed(selected[1]) and year in " ".join(selected[1:3]):
        require(len(selected) > 30 and len("".join(selected)) > 10000)
        mode = "lecture"
    else:
        require(signed(selected[-2]) and year in selected[-1])
    return vi("\n".join(selected)), dict(
        boundaries=mode,
        first_nonblank=left + 1,
        last_nonblank=end,
        footer=True,
        year=year,
    )


def pages(raw):
    import pymupdf

    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        require(0 < len(doc) <= 500)
        return [page.get_text("text").splitlines() for page in doc]


def article(doc, title):
    require(len(doc) == 2 and all(any(t.strip() for t in page) for page in doc))
    lines = [s.strip() for pg in doc for s in pg if s.strip()]
    require(
        len(lines) >= 4
        and key(lines[0]) == key(title)
        and "hồng chí" in lines[-2].casefold()
        and re.search(
            r"\b24\s+tháng\s+(?:Năm|0?5),?\s+(?:năm\s+)?2015\b", lines[-1], re.I
        )
    )
    return vi("\n".join(lines)), dict(boundaries="full_pdf", pages=[1, 2], year="2015")


def poem(doc, title, ev, date):
    start = ev["page"] - 1
    last = ev["date_page"]
    require(0 <= start < last <= len(doc) and last - start <= 2)
    lines = [
        s.strip()
        for pg in doc[start:last]
        for s in pg
        if s.strip() and not s.strip().isdigit()
    ]
    (mid,) = [
        i
        for i, s in enumerate(lines)
        if s.casefold().endswith("nghĩa:") and len(s) < 16
    ]
    require(
        any(key(s) == key(title) for s in lines[:mid])
        and any("phiên âm" in s.casefold() for s in lines[:mid])
    )
    year, month, day = map(int, date.split("-"))
    pattern = rf"\b0?{day}\s+tháng\s+0?{month}\s+(?:năm\s+)?{year}\b"
    end = next(
        (
            i
            for i, s in enumerate(lines[mid + 1 :], mid + 1)
            if re.search(pattern, s, re.I)
        ),
        None,
    )
    require(
        end
        and 5 <= end - mid - 1 <= 12
        and not any("phiên âm" in s.casefold() for s in lines[mid + 1 : end])
    )
    return vi("\n".join(lines[mid + 1 : end + 1])), dict(
        boundaries="anthology_meaning",
        pages=[start + 1, last],
        first_nonblank=mid + 2,
        last_nonblank=end + 1,
        date=date,
    )


def archive(home, r):
    require(
        r["status"] == "ok"
        and r["path"] == f"blobs/{r['sha256']}.{r['format']}"
        and r["lang"] == "vi"
        and r["format"] in ("html", "pdf")
    )
    return checked(home / "acquisition" / r["path"], r["sha256"])


def trusted(url):
    parts = urlsplit(url)
    require(
        parts.scheme == "https"
        and parts.netloc == "vn.minghui.org"
        and not parts.query
        and not parts.fragment
    )
    return url


def recover(home):
    base = home / "acquisition"

    def load(path, expected):
        return json.loads(checked(path, expected))

    registry = load(SOURCE / "philosophy/works.json", REGISTRY_SHA256)["works"]
    plans = {o["id"]: o for o in load(ARCHIVE / "final_plan.json", PLAN)["outputs"]}
    items = {o["id"]: o for o in load(ARCHIVE / "staged_sources.json", STAGED)["items"]}
    worksheet = Path(__file__).resolve().parents[1] / "wiki/recovery.csv"
    sheet = {
        o["work_id"]: o
        for o in csv.DictReader(checked(worksheet, SHEET).decode().splitlines())
    }
    records = {
        o["url"]: o
        for o in map(json.loads, checked(base / "manifest.jsonl", BASE).splitlines())
    }
    queue = {
        o["registry_id"]: o
        for o in map(
            json.loads, checked(home / "reconciliation/queue.jsonl", QUEUE).splitlines()
        )
        if o["lang"] == "vi"
    }
    docs = {}
    output = []
    files = {}
    for i, work in enumerate(registry):
        wid = work["work_id"]
        if wid not in sheet:
            continue
        target = sheet[wid]
        language = work["languages"]["vi"]
        require(
            language["status"] == "skipped"
            and language["manifest_output_id"] == target["manifest_output_id"]
        )
        plan = plans[target["manifest_output_id"]]
        item = items[plan["source_item_id"]]
        url = trusted(plan["source_url"])
        raw = records[url]
        title = work["titles"]["vi"]
        require(
            item["language"] == plan["language"] == "vi"
            and item["id"] == raw["work_id"]
        )
        require(key(title) == key(plan["title"]) == key(raw["title"]))
        (trace,) = [x for x in item["sources"] if x["url"] == url]
        require(
            trace["sha256"] == raw["sha256"]
            and urlsplit(raw["parent_url"]).netloc == "vi.falundafa.org"
        )
        html = BeautifulSoup(archive(home, raw), "html.parser")
        require(key(title) in key(html.get_text(" ")))
        proof = dict(
            title=title,
            parent_url=raw["parent_url"],
            shell_url=url,
            shell_sha256=raw["sha256"],
            shell_final_url=trusted(trace["final_url"]),
            source_item_id=item["id"],
            manifest_output_id=plan["id"],
            dates=item["dates"],
            proxy_recorded=False,
        )
        row = dict(
            work_id=wid,
            lang="vi",
            evidence=proof,
            status="held",
            reason="no_checked_body",
        )
        output.append(row)
        if target["status"] == "review":
            relative = target["source_file"]
            require(re.fullmatch(r"teachings/vi/jingwen/[^/]+\.md", relative))
            md = checked(MAY / relative, target["sha256"])
            proof.update(raw_path=relative, raw_sha256=target["sha256"])
            if i == 57:
                row["reason"] = "navigation_only"
                continue
            text, span = writing(md, title, url, item["dates"][0][-4:])
            kind = "may_markdown"
            label = "Minh Huệ · 2026-05-04"
        else:
            entry = queue[wid]
            require(entry["shell"]["url"] == url)
            ev = next(
                (x for x in entry["evidence"] if x["sha256"] in (ARTICLE, POEMS)), None
            )
            if not ev:
                continue
            docrow = records[trusted(ev["url"])]
            require(docrow["sha256"] == ev["sha256"] and docrow["format"] == "pdf")
            if ev["sha256"] not in docs:
                docs[ev["sha256"]] = pages(archive(home, docrow))
            doc = docs[ev["sha256"]]
            proof.update(
                raw_path=docrow["path"],
                raw_sha256=ev["sha256"],
                parent_url=docrow["parent_url"],
            )
            if ev["sha256"] == ARTICLE:
                require(
                    docrow["parent_url"] == url and docrow["work_id"] == raw["work_id"]
                )
                text, span = article(doc, title)
                kind = "linked_pdf"
                label = "Minh Huệ · PDF"
            else:
                require(key(docrow["title"]) == "hồng ngâm iv")
                text, span = poem(doc, title, ev, entry["date"])
                kind = "anthology_alternative"
                label = "Hồng Ngâm IV · bản nghĩa"
            url = ev["url"]
        proof.update(span)
        body = text.encode()
        sha = digest(body)
        path = f"{sha}.txt"
        require(path not in files)
        files[path] = body
        row.update(
            status="available",
            reason=None,
            provenance=kind,
            edition=label,
            source_sha256=sha,
            source_path=path,
            chapter_id=f"recovered-{wid}",
            url=url,
            certified=False,
        )
    require(len(output) == 50)
    return output, files


def rescue(home):
    """Bounded independent witness for the absent lecture fragment, never a full edition."""
    from . import alignment, alignment_check

    pairs = json.loads(
        checked(home / "pilot/alignment/archive-candidates.json", alignment_check.EXTRA)
    )
    (row,) = pairs["p1_3"]["candidates"]
    require(
        row["lang"] == "vi"
        and row["source_kind"] == "archive"
        and row["source_sha256"] == alignment.EXTRA
        and row["may_sha256"] == alignment.MAY
    )
    matches, _, _ = alignment_check.load_snapshot(home)
    require(
        matches["p1_3"]["text"] == row["text"]
        and matches["p1_3"]["reviewed"] == "model_match"
    )
    doc = checked(
        ARCHIVE.parent / row["archive_relative_path"], alignment.EXTRA
    ).decode()
    may = checked(MAY / "teachings/vi/other/gp-my-quoc-1997.md", alignment.MAY).decode()
    require(
        row["url"] in may[:512]
        and row["text"]
        == doc[row["start_offset"] : row["end_offset"]]
        == may[row["may_start_offset"] : row["may_end_offset"]]
    )
    vi(row["text"])
    return {
        k: row[k]
        for k in (
            "lang",
            "edition",
            "work_id",
            "chapter_id",
            "source_sha256",
            "start_offset",
            "end_offset",
            "text",
            "url",
            "via_proxy",
            "may_sha256",
            "may_start_offset",
            "may_end_offset",
        )
    }


def inventory(home):
    registry = json.loads(checked(SOURCE / "philosophy/works.json", REGISTRY_SHA256))[
        "works"
    ]
    plans = {
        o["id"]: o
        for o in json.loads(checked(ARCHIVE / "final_plan.json", PLAN))["outputs"]
    }
    records = {
        o["url"]: o
        for o in map(
            json.loads, checked(home / "acquisition/manifest.jsonl", BASE).splitlines()
        )
    }
    recovered = {r["work_id"]: r["provenance"] for r in iter_editions(home=home)}
    rows = []
    for work in registry:
        original = []
        held = []
        for lang in ("vi", "en", "zh-Hans"):
            info = work["languages"].get(lang)
            if not info:
                continue
            if info["status"] == "included":
                original.append(lang)
                continue
            if lang == "vi":
                continue
            url = plans[info["manifest_output_id"]]["source_url"]
            r = records[url]
            require(
                r["lang"] == lang
                and r["status"] == "ok"
                and r["path"] == f"blobs/{r['sha256']}.{r['format']}"
            )
            raw = checked(home / "acquisition" / r["path"], r["sha256"])
            proof = dict(lang=lang, sha256=r["sha256"], url=url, reason=info["reason"])
            if lang == "en":
                require(r["text_status"] == "short_or_shell")
            else:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    (info,) = [
                        i for i in z.infolist() if i.filename.lower().endswith(".pdf")
                    ]
                    require(info.file_size <= 128 * 1024**2)
                    pdf = z.read(info)
                ts = pages(pdf)
                letters = "".join(s for pg in ts for s in pg)
                proof.update(
                    pdf_sha256=digest(pdf),
                    pages=len(ts),
                    han_chars=len(re.findall(r"[\u3400-\u9fff]", letters)),
                    script_ok=simplified(letters),
                )
            held.append(proof)
        rows.append(
            dict(
                work_id=work["work_id"],
                original=original,
                vi_recovery=recovered.get(work["work_id"]),
                other_held=held,
            )
        )
    return dict(registry_sha256=REGISTRY_SHA256, works=rows, rescue=rescue(home))


def build(home):
    output, files = recover(home)
    data = _json(output).encode()
    require(digest(data) == DIGEST)
    directory = private(home / "sentences")
    target = directory / "recovery"
    if target.exists():
        private(target)
        for name, raw in {**files, "editions.json": data}.items():
            require((target / name).stat().st_mode & 0o077 == 0)
            checked(target / name, digest(raw))
    else:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            for name, raw in {**files, "editions.json": data}.items():
                path = Path(tmp) / name
                path.write_bytes(raw)
                path.chmod(0o600)
            Path(tmp).rename(target)
    appendix = _json(inventory(home)).encode()
    out = target / "inventory.json"
    if out.exists():
        checked(out, digest(appendix))
    else:
        with tempfile.TemporaryDirectory(dir=target) as folder:
            file = Path(folder) / "inventory"
            file.write_bytes(appendix)
            file.chmod(0o600)
            os.link(file, out)
    return dict(
        inventory_sha256=digest(appendix),
        sha256=digest(data),
        counts=dict(Counter(r.get("provenance", r["reason"]) for r in output)),
    )


def iter_editions(*, home=None):
    home = home or home_dir()
    folder = home / "sentences/recovery"
    require(
        folder.resolve() == folder
        and folder.is_dir()
        and folder.stat().st_mode & 0o077 == 0
        and folder.stat().st_uid == os.getuid()
    )
    rows = json.loads(
        checked(folder / "editions.json", DIGEST), object_pairs_hook=_unique
    )
    for r in rows:
        if r["status"] != "available":
            continue
        text = checked(folder / r["source_path"], r["source_sha256"]).decode()
        yield dict(
            **{
                k: r[k]
                for k in (
                    "work_id",
                    "lang",
                    "edition",
                    "source_sha256",
                    "url",
                    "chapter_id",
                    "source_path",
                    "provenance",
                )
            },
            text=vi(text),
        )


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.addaudithook(_offline)
    os.umask(0o077)
    print(_json(build(home_dir())))


if __name__ == "__main__":
    main()
