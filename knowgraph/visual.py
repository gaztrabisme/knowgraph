"""Offline image recall. Matches are unverified visual leads and never quote evidence."""

from __future__ import annotations

import argparse
from contextlib import closing, ExitStack
import hashlib
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import sqlite3

import numpy as np
from PIL import Image, ImageOps

from . import acquisition as archive, store
from .partner import home_dir, validated

MAX_BYTES = 32 * 1024**2
MAX_PIXELS = 40_000_000
RECIPE = f"{store.MODEL}@{store.REVISION}:image-rgb1536-v1"


def _vec(v):
    v = np.asarray(v, dtype="<f4")
    if (
        v.shape != (store.DIM,)
        or not np.isfinite(v).all()
        or abs(float(np.linalg.norm(v)) - 1) > 0.001
    ):
        raise ValueError("Expected a normalized visual vector")
    return v


def _read(root, rel, digest, *, pdf=False):
    limit = archive.MAX_PDF if pdf else MAX_BYTES
    if not isinstance(rel, str) or not re.fullmatch(r"[0-9a-f]{64}", digest or ""):
        raise ValueError("Invalid image reference")
    root = Path(root).absolute()
    path = root / rel
    if (
        Path(rel).is_absolute()
        or ".." in Path(rel).parts
        or path.resolve() != path
        or not path.is_file()
    ):
        raise ValueError("Expected regular file inside acquisition")
    if not 0 < path.stat().st_size <= limit:
        raise ValueError("Image exceeds byte budget")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Asset checksum mismatch")
    return data


def _rgb(data):
    try:
        with Image.open(
            BytesIO(data), formats=["PNG", "JPEG", "GIF", "WEBP", "TIFF", "BMP"]
        ) as image:
            if image.width * image.height > MAX_PIXELS or max(image.size) > 12_000:
                raise ValueError("Image exceeds pixel budget")
            image.thumbnail((1536, 1536))
            return ImageOps.exif_transpose(image).convert("RGB")
    except (Image.DecompressionBombError, OSError) as e:
        raise ValueError("Cannot safely read image") from e


def _identity(row):
    if row.get("scanned") is not True:
        if row.get("page") is not None:
            raise ValueError("Unexpected page")
        return row["sha256"]
    page = row.get("page")
    if (
        type(page) is not int
        or not 1 <= page <= archive.MAX_PAGES
        or row.get("format") not in {"pdf", "zip"}
    ):
        raise ValueError("Invalid PDF page reference")
    if row["format"] == "zip" and (
        type(row.get("member_index")) is not int
        or not isinstance(row.get("member"), str)
    ):
        raise ValueError("Incomplete member reference")
    return hashlib.sha256(
        json.dumps(
            [
                row["sha256"],
                row["format"],
                row.get("member_index"),
                row.get("member"),
                page,
            ]
        ).encode()
    ).hexdigest()


def _render(row, data):
    if not row.get("scanned"):
        return _rgb(data)
    if row["format"] == "zip":
        for index, (member, ext, payload) in enumerate(archive._zip_members(data)):
            if index == row["member_index"]:
                if ext != "pdf" or member != row["member"]:
                    raise ValueError("Mismatched PDF member")
                data = payload
                break
        else:
            raise ValueError("Unknown member")
    import pymupdf as fitz

    with fitz.open(stream=data, filetype="pdf") as doc:
        if not row["page"] <= doc.page_count <= archive.MAX_PAGES:
            raise ValueError("Page outside PDF")
        page = doc.load_page(row["page"] - 1)
        size = (page.rect.width, page.rect.height)
        if not all(math.isfinite(v) and 0 < v <= 100_000 for v in size):
            raise ValueError("Invalid PDF page size")
        zoom = min(1.5, 1536 / max(size))
        pix = page.get_pixmap(
            matrix=fitz.Matrix(zoom, zoom),
            colorspace=fitz.csRGB,
            alpha=False,
            annots=False,
        )
        if not 0 < pix.width * pix.height <= MAX_PIXELS:
            raise ValueError("Invalid bitmap")
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _records(manifest, acquisition=None):
    sources = None
    path = Path(manifest).absolute()
    if path.resolve() != path or not path.is_file():
        raise ValueError("Expected a regular image manifest")
    with path.open("r", encoding="utf-8") as src:
        for line in src:
            if not line.strip():
                continue
            row = json.loads(line)
            if (
                row.get("lang") not in store.LANGUAGES
                or row.get("derived")
                or row.get("status", "ok") != "ok"
            ):
                raise ValueError("Unapproved image")
            # The acquisition retains site decoration for audit. Keep it out of visual recall.
            if not row.get("scanned") and re.search(
                r"/(?:hzpic|shared|local|html_v2/images|s/images|wp-content)/|/(?:nav|icon|logo|arrow|spacer|button|1pix|darkBlueDot|whiteDot|bigA|smallA|print)[-_.0-9]",
                row.get("url", ""),
                re.I,
            ):
                continue
            if "source" in row:
                if acquisition is not None:
                    if sources is None:
                        root = archive._archive(acquisition)
                        sources = {
                            item["url"]: item
                            for item in map(
                                json.loads,
                                archive._read(
                                    root, "manifest.jsonl", archive.MAX_MANIFEST
                                ).splitlines(),
                            )
                            if item.get("status") == "ok"
                        }
                    origin = sources.get(row["url"])
                    expected = archive.reader_reference(origin or {})
                    if expected != {
                        k: row[k]
                        for k in ("reader", "reader_page", "reader_url")
                        if k in row
                    }:
                        raise ValueError("Reader page provenance mismatch")
                    if (
                        not origin
                        or (
                            origin["path"],
                            origin["lang"],
                            origin["sha256"],
                            origin["format"],
                        )
                        != (
                            row["source"],
                            row["lang"],
                            row["raw_sha256"],
                            row["format"],
                        )
                        or row.get("verified") is not False
                        or row.get("review_required") is not True
                    ):
                        raise ValueError("Visual source provenance mismatch")
                row["path"] = row["source"]
                row["sha256"] = row.get("raw_sha256")
            if type(row.get("scanned", False)) is not bool:
                raise ValueError("Invalid page flag")
            yield row


def _database(location):
    path = Path(location).absolute()
    if path.resolve() != path:
        raise ValueError("Visual cache cannot contain symlinks")
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute(
        "CREATE TABLE IF NOT EXISTS vectors(recipe TEXT, digest TEXT, vector BLOB NOT NULL, PRIMARY KEY(recipe,digest))"
    )
    return db


def index(manifest, acquisition, cache, limit=None, batch_size=1):
    if not 1 <= batch_size <= 8:
        raise ValueError("Expected a small visual batch")
    counts = {"embedded": 0, "reused": 0}
    previous = data = None
    with closing(_database(cache)) as db, ExitStack() as images:
        pending = {}

        def flush():
            if not pending:
                return
            vectors = store.embed(list(pending.values()), vision=True)
            if len(vectors) != len(pending):
                raise ValueError("Incomplete visual batch")
            with db:
                db.executemany(
                    "INSERT OR IGNORE INTO vectors VALUES(?,?,?)",
                    [(RECIPE, d, _vec(v).tobytes()) for d, v in zip(pending, vectors)],
                )
            counts["embedded"] += len(pending)
            pending.clear()
            images.close()

        for row in _records(manifest, acquisition):
            if limit is not None and counts["embedded"] + len(pending) >= limit:
                break
            digest = _identity(row)
            source = (row["path"], row["sha256"], row.get("format"))
            if source != previous:
                data = _read(
                    acquisition,
                    row["path"],
                    row["sha256"],
                    pdf=row.get("format") == "pdf",
                )
                previous = source
            rec = db.execute(
                "SELECT vector FROM vectors WHERE recipe=? AND digest=?",
                (RECIPE, digest),
            ).fetchone()
            if rec:
                _vec(np.frombuffer(rec[0], dtype="<f4"))
                counts["reused"] += 1
                continue
            if digest in pending:
                counts["reused"] += 1
                continue
            pending[digest] = images.enter_context(_render(row, data))
            if len(pending) >= batch_size:
                flush()
        flush()
    return counts


def query(text, manifest, acquisition, cache, k=5):
    if not validated(text) or not 1 <= k <= 50:
        raise ValueError("Invalid query or return count")
    vector = _vec(store.embed([text], query=True)[0])
    hits = []
    seen = set()
    with closing(_database(cache)) as db:
        for row in _records(manifest, acquisition):
            digest = _identity(row)
            if digest in seen:
                continue
            rec = db.execute(
                "SELECT vector FROM vectors WHERE recipe=? AND digest=?",
                (RECIPE, digest),
            ).fetchone()
            if rec:
                score = float(_vec(np.frombuffer(rec[0], dtype="<f4")) @ vector)
                hits.append((score, digest, row))
                seen.add(digest)
    out = []
    for score, digest, row in sorted(hits, key=lambda h: (-h[0], h[1]))[:k]:
        _read(acquisition, row["path"], row["sha256"], pdf=row.get("format") == "pdf")
        out.append(
            dict(
                kind="visual_candidate",
                verified=False,
                score=score,
                **{
                    key: row.get(key)
                    for key in (
                        "path",
                        "sha256",
                        "url",
                        "lang",
                        "work_id",
                        "edition",
                        "member",
                        "member_index",
                        "image_id",
                        "reader",
                        "reader_page",
                        "reader_url",
                        "page",
                    )
                },
            )
        )
    return out


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    home = home_dir()
    for action in ("index", "query"):
        p = sub.add_parser(action)
        p.add_argument(
            "--manifest", type=Path, default=home / "candidates/images.jsonl"
        )
        p.add_argument("--acquisition", type=Path, default=home / "acquisition")
        p.add_argument("--cache", type=Path, default=home / "visual/images.sqlite")
        if action == "index":
            p.add_argument("--batch-size", type=int, default=1)
            p.add_argument("--limit", type=int, help="New images to embed this run")
        else:
            p.add_argument("text")
            p.add_argument("-k", type=int, default=5)
    args = vars(parser.parse_args())
    action = args.pop("action")
    result = index(**args) if action == "index" else query(**args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
