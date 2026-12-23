"""Private offline bounded archive importer."""

from __future__ import annotations
import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
import zipfile
from urllib.parse import urljoin

from .partner import simplified, validated

ALLOWED_LANGS = {"en", "vi", "zh-Hans"}
TEXT_FORMATS = {"html", "md", "txt", "pdf", "docx"}
ZIP_FORMATS = {"html", "md", "txt", "pdf", "docx"}
IMAGE_FORMATS = {"png", "gif", "jpg", "jpeg", "webp"}
MAX_LINE, MAX_ROWS, MAX_MANIFEST = 512 * 1024, 10000, 64 * 1024 * 1024
MAX_PDF = 300 * 1024**2
MAX_SRC, MAX_TEXT, MAX_ROW = 16 * 1024 * 1024, 4 * 1024 * 1024, 8 * 1024 * 1024
MAX_PAGES, MAX_ZMEM, MAX_ZFILE, MAX_ZTOTAL, MAX_PASS = (
    1000,
    512,
    16 * 1024 * 1024,
    64 * 1024 * 1024,
    10000,
)
HEX = re.compile(r"^[0-9a-f]{64}$")
REASONS = ("non-ok", "index", "unsupported", "corrupt", "empty", "duplicates")
FIELDS = (
    "url",
    "lang",
    "kind",
    "work_id",
    "title",
    "edition",
    "format",
    "status",
    "path",
    "sha256",
)


class AcquisitionError(Exception):
    pass


class RowError(Exception):
    def __init__(self, reason, detail=""):
        self.reason, self.detail = reason, detail
        super().__init__(detail or reason)


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _slug(v):
    return re.sub(r"[^a-z0-9]+", "-", str(v).lower()).strip("-")[:24] or "x"


def _key(v):
    return _slug(v) + "-" + _sha(str(v).encode())[:8]


def _parts(rel):
    if (
        not isinstance(rel, str)
        or not rel
        or "\x00" in rel
        or "\\" in rel
        or rel.startswith("/")
    ):
        raise RowError("corrupt", "invalid path")
    parts = rel.split("/")
    if any(x in ("", ".", "..") for x in parts):
        raise RowError("corrupt", "path traversal")
    return parts


def _file(root, rel):
    parts = _parts(rel)
    cur = root
    for part in parts[:-1]:
        cur = os.path.join(cur, part)
        try:
            st = os.lstat(cur)
        except OSError as e:
            raise RowError("corrupt", "missing path component") from e
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise RowError("corrupt", "unsafe path component")
    path = os.path.join(cur, parts[-1])
    try:
        st = os.lstat(path)
    except OSError as e:
        raise RowError("corrupt", "missing file") from e
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise RowError("corrupt", "unsafe file")
    try:
        inside = os.path.commonpath([root, os.path.realpath(path)]) == root
    except ValueError:
        inside = False
    if not inside:
        raise RowError("corrupt", "path escapes archive")
    return path, st


def _read(root, rel, limit):
    path, st = _file(root, rel)
    if st.st_size > limit:
        raise RowError("corrupt", "source too large")
    try:
        with os.fdopen(
            os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)), "rb"
        ) as fh:
            data = fh.read(limit + 1)
    except OSError as e:
        raise RowError("corrupt", "cannot read source") from e
    if len(data) > limit:
        raise RowError("corrupt", "source too large")
    return data


def _bound(text):
    if len(text) > MAX_TEXT:
        raise RowError("corrupt", "text too large")
    return text


_DROP = {
    "script",
    "style",
    "nav",
    "noscript",
    "template",
    "iframe",
    "form",
    "svg",
    "head",
    "footer",
}
_BLOCK = {
    "address",
    "article",
    "aside",
    "blockquote",
    "dd",
    "div",
    "dl",
    "dt",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "tr",
    "ul",
}


def _clean(text):
    # Preserve original spaces and indentation, including non-breaking spaces in verse.
    return text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")


def _html(raw, diagnostics=None):
    try:
        from bs4 import BeautifulSoup
    except ImportError as e:
        raise RowError("corrupt", "bs4 unavailable") from e
    try:
        soup = BeautifulSoup(raw, "html.parser")
    except Exception as e:
        raise RowError("corrupt", "invalid html") from e
    for tag in soup(list(_DROP)):
        tag.decompose()
    for tag in soup.find_all(attrs={"role": "navigation"}):
        tag.decompose()
    for tag in soup.find_all("br"):
        tag.replace_with("\n")
    for tag in soup.find_all(list(_BLOCK)):
        tag.append(
            "\n\n"
            if tag.name in {"p", "h1", "h2", "h3", "h4", "h5", "h6", "pre"}
            else "\n"
        )
    body = (
        soup.select_one("article, .article-body, .article-content, #article-content")
        or soup.body
        or soup
    )
    # The historical English edition embeds words as tiny GIFs with no alt text.
    # Preserve object positions for manual inspection without guessing characters.
    urls = []
    if diagnostics and diagnostics.get("lang") == "en":
        for image in body.find_all("img", src=True):
            url = urljoin(diagnostics["url"], image["src"])
            if re.fullmatch(
                r"https?://en\.falundafa\.org/hzpic/[a-zA-Z0-9]+\.gif", url
            ):
                urls.append(url.replace("http://", "https://", 1))
                image.replace_with("\ufffc")
    text = _bound(_clean(body.get_text()))
    if urls:
        offsets = [i for i, ch in enumerate(text) if ch == "\ufffc"]
        if len(offsets) != len(urls):
            raise RowError("corrupt", "ambiguous glyph markers")
        diagnostics["inline_glyphs"] = [
            {"offset": i, "url": u} for i, u in zip(offsets, urls)
        ]
    return text


def _plain(raw):
    try:
        return _bound(raw.decode("utf-8"))
    except UnicodeDecodeError as e:
        raise RowError("corrupt", "text not utf-8") from e


def _zname(name):
    body = name[:-1] if name.endswith("/") else name
    parts = body.split("/") if body else []
    if (
        not name
        or "\x00" in name
        or "\\" in name
        or name.startswith("/")
        or not body
        or any(x in ("", ".", "..") for x in parts)
        or ":" in parts[0]
    ):
        raise RowError("corrupt", "unsafe zip member path")


def _zinfos(z, allowed):
    infos = z.infolist()
    if len(infos) > MAX_ZMEM:
        raise RowError("corrupt", "too many zip members")
    out, total = [], 0
    seen = set()
    for info in infos:
        name = info.filename
        isdir = info.is_dir() or name.endswith("/")
        _zname(name)
        if info.orig_filename != name or name in seen:
            raise RowError("corrupt", "ambiguous zip member")
        seen.add(name)
        kind = stat.S_IFMT((info.external_attr >> 16) & 0xFFFF)
        if isdir:
            if kind not in (0, stat.S_IFDIR):
                raise RowError("corrupt", "bad zip directory")
            continue
        if kind not in (0, stat.S_IFREG) or info.flag_bits & 1:
            raise RowError("corrupt", "bad zip member")
        if info.file_size > MAX_ZFILE or total + info.file_size > MAX_ZTOTAL:
            raise RowError("corrupt", "zip member too large")
        total += info.file_size
        base = name.rsplit("/", 1)[-1]
        ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
        if allowed is not None and ext not in allowed:
            raise RowError("unsupported", "unsupported zip member: " + name)
        out.append((info, ext))
    return out


def _zread(z, info, limit):
    if info.file_size > limit:
        raise RowError("corrupt", "zip member too large")
    try:
        with z.open(info, "r") as fh:
            data = fh.read(limit + 1)
    except Exception as e:
        raise RowError("corrupt", "corrupt zip member") from e
    if len(data) > limit:
        raise RowError("corrupt", "zip member too large")
    return data


def _docx(raw):
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except Exception as e:
        raise RowError("corrupt", "invalid docx") from e
    with z:
        target = next(
            (i for i, _ in _zinfos(z, None) if i.filename == "word/document.xml"), None
        )
        if target is None:
            raise RowError("corrupt", "docx missing document.xml")
        xml = _zread(z, target, MAX_ZFILE)
    if b"\x00" in xml or b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise RowError("corrupt", "unsafe docx xml")
    try:
        from xml.etree import ElementTree as ET

        root = ET.fromstring(xml)
    except Exception as e:
        raise RowError("corrupt", "invalid docx xml") from e

    def local(tag):
        return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""

    lines = []
    for para in root.iter():
        if local(para.tag) != "p":
            continue
        parts = []
        for el in para.iter():
            tag = local(el.tag)
            if tag == "t":
                parts.append(el.text or "")
            elif tag == "tab":
                parts.append("\t")
            elif tag in ("br", "cr"):
                parts.append("\n")
        lines.append("".join(parts))
    return _bound("\n".join(lines))


def _pdf(raw, diagnostics):
    try:
        import pymupdf as fitz
    except Exception as e:
        raise RowError("corrupt", "fitz unavailable") from e
    try:
        if hasattr(fitz, "TOOLS"):
            fitz.TOOLS.mupdf_warnings()
        doc = fitz.open(stream=raw, filetype="pdf")
    except Exception as e:
        raise RowError("corrupt", "invalid pdf") from e
    try:
        try:
            count = int(doc.page_count)
        except Exception as e:
            raise RowError("corrupt", "invalid pdf page count") from e
        if count > MAX_PAGES:
            raise RowError("corrupt", "too many pdf pages")
        pages, total = [], 0
        for index in range(count):
            try:
                page = doc.load_page(index) if hasattr(doc, "load_page") else doc[index]
                try:
                    text = page.get_text("layout")
                except Exception:
                    text = page.get_text("text")
            except Exception as e:
                raise RowError("corrupt", "pdf page extraction failed") from e
            if not isinstance(text, str):
                raise RowError("corrupt", "invalid pdf text")
            total += len(text)
            if len(text) > MAX_TEXT or total > MAX_ROW:
                raise RowError("corrupt", "pdf text too large")
            pages.append(text)
        return pages
    finally:
        if hasattr(fitz, "TOOLS"):
            reports = fitz.TOOLS.mupdf_warnings().splitlines()
            if reports:
                diagnostics["pdf_warning_lines"] = diagnostics.get(
                    "pdf_warning_lines", 0
                ) + len(reports)
        try:
            doc.close()
        except Exception:
            pass


def _text(fmt, raw):
    if fmt in ("md", "txt"):
        return _plain(raw)
    if fmt == "html":
        return _html(raw)
    if fmt == "docx":
        return _docx(raw)
    raise RowError("unsupported", "unsupported format: " + fmt)


def _add_pdf(units, scans, pages, member, index):
    for page_no, text in enumerate(pages, 1):
        item = {
            "member": member,
            "member_index": index,
            "page": page_no,
            "format": "pdf",
        }
        if text.strip():
            units.append({**item, "text": text})
        else:
            scans.append(item)


def _zip_members(raw):
    """Yield flattened files, reading at most one level of embedded ZIPs.

    Keep original name + global member index. A nested reference uses !/ as
    a display delimiter. Never extract member names to disk.
    """
    member_count = byte_count = 0

    def walk(payload, prefix=""):
        nonlocal member_count, byte_count
        try:
            z = zipfile.ZipFile(io.BytesIO(payload))
        except Exception as e:
            raise RowError("corrupt", "invalid zip") from e
        with z:
            entries = _zinfos(z, None)
            member_count += len(entries)
            byte_count += sum(i.file_size for i, _ in entries)
            if member_count > MAX_ZMEM or byte_count > MAX_ZTOTAL:
                raise RowError("corrupt", "expanded ZIP budget exceeded")
            for info, ext in entries:
                name = prefix + info.filename
                if info.filename.startswith("__MACOSX/") or info.filename.rsplit(
                    "/", 1
                )[-1].startswith(("._", ".DS_Store")):
                    yield name, "metadata", None
                elif ext == "zip" and not prefix:
                    yield from walk(_zread(z, info, MAX_ZFILE), name + "!/")
                elif ext in ZIP_FORMATS:
                    yield name, ext, _zread(z, info, MAX_ZFILE)
                else:
                    yield name, ext, None

    yield from walk(raw)


def _units(fmt, raw, skipped, diagnostics=None):
    if diagnostics is None:
        diagnostics = {}
    units, scans = [], []
    if fmt == "zip":
        for index, (name, ext, data) in enumerate(_zip_members(raw)):
            if data is None:
                skipped.append(name)
                continue
            if ext == "pdf":
                _add_pdf(units, scans, _pdf(data, diagnostics), name, index)
            else:
                units.append(
                    {
                        "text": _text(ext, data),
                        "member": name,
                        "member_index": index,
                        "page": None,
                        "format": ext,
                    }
                )
            if (
                len(units) + len(scans) > MAX_PAGES
                or sum(len(u["text"]) for u in units) > MAX_ROW
            ):
                raise RowError("corrupt", "archive text or page budget exceeded")
        if not units and not scans:
            if skipped:
                raise RowError("unsupported", "no supported zip members")
            raise RowError("empty", "zip has no files")
        return units, scans
    if fmt == "pdf":
        _add_pdf(units, scans, _pdf(raw, diagnostics), None, None)
        return units, scans
    units.append(
        {
            "text": _html(raw, diagnostics) if fmt == "html" else _text(fmt, raw),
            "member": None,
            "member_index": None,
            "page": None,
            "format": fmt,
        }
    )
    return units, scans


def _locator(unit):
    parts = []
    if unit["member_index"] is not None:
        parts.append(
            f"m{unit['member_index']}-{_sha(str(unit['member']).encode())[:8]}"
        )
    if unit["page"] is not None:
        parts.append(f"p{unit['page']}")
    return "-".join(parts) or "f"


def _derived(root, value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise RowError("corrupt", "invalid derived_markdown")
    rel, digest = value.get("path"), value.get("sha256")
    if not isinstance(rel, str) or not isinstance(digest, str) or not HEX.match(digest):
        raise RowError("corrupt", "invalid derived_markdown")
    cur = root
    for part in _parts(rel):
        cur = os.path.join(cur, part)
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            break
        except OSError as e:
            raise RowError("corrupt", "cannot inspect derived path") from e
        if stat.S_ISLNK(st.st_mode):
            raise RowError("corrupt", "derived path symlink")
    if os.path.isfile(cur) and _sha(_read(root, rel, MAX_SRC)) != digest:
        raise RowError("corrupt", "derived checksum mismatch")
    return {"path": rel, "sha256": digest, "review_required": True}


def _archive(path):
    path = os.path.abspath(os.fspath(path))
    if os.path.islink(os.path.normpath(path)):
        raise AcquisitionError("archive must not be a symlink")
    try:
        st = os.lstat(path)
    except OSError as e:
        raise AcquisitionError("archive does not exist") from e
    if not stat.S_ISDIR(st.st_mode):
        raise AcquisitionError("archive is not a directory")
    root = os.path.realpath(path)
    try:
        _file(root, "manifest.jsonl")
    except RowError as e:
        raise AcquisitionError("invalid manifest: " + e.detail) from e
    return root


def _output(path, archive):
    path = os.path.abspath(os.fspath(path))
    if os.path.commonpath([archive, os.path.realpath(path)]) == archive:
        raise AcquisitionError("output under archive")
    if os.path.islink(os.path.dirname(path)):
        raise AcquisitionError("output parent is a symlink")
    if os.path.lexists(path):
        raise AcquisitionError("output already exists")
    try:
        os.mkdir(path, 0o700)
        os.chmod(path, 0o700)
    except OSError as e:
        raise AcquisitionError("cannot create output") from e
    return path


def _new(path, mode="w"):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
        return os.fdopen(
            fd,
            "wb" if "b" in mode else "w",
            **({} if "b" in mode else {"encoding": "utf-8", "newline": "\n"}),
        )
    except OSError as e:
        raise AcquisitionError("cannot create output file") from e


def _doc_out(docs, digest, text):
    try:
        os.mkdir(docs, 0o700)
    except FileExistsError:
        pass
    except OSError as e:
        raise AcquisitionError("cannot create documents directory") from e
    path = os.path.join(docs, digest + ".txt")
    if os.path.islink(path):
        raise AcquisitionError("unsafe document path")
    if os.path.isfile(path):
        return
    try:
        with _new(path, "wb") as fh:
            fh.write(text.encode("utf-8"))
    except AcquisitionError:
        if not os.path.isfile(path):
            raise


def reader_reference(row):
    """Keep the wrapper number distinct from image filenames and printed pages."""
    key = row.get("reader")
    if not key:
        return {}
    parent = row.get("parent_url", "")
    match = re.fullmatch(
        r"https://gb\.falundafa\.org/chigb/(?:[a-z0-9_-]+/)*hy([3-6])[-_]([0-9]{2,4})\.htm",
        parent,
    )
    if not match or {"3": "III", "4": "IV", "5": "V", "6": "VI"}[match[1]] != key:
        raise RowError("index", "invalid reader wrapper reference")
    return {"reader": key, "reader_page": int(match[2]), "reader_url": parent}


def _image(row, fmt, rel, digest, scan=None):
    loc = _locator(scan) if scan else "f"
    record = {
        **reader_reference(row),
        "verified": False,
        "review_required": True,
        "image_id": f"{_key(row['lang'])}:{_key(row['work_id'])}:{_key(row['edition'])}:{digest}:{_sha(rel.encode())[:16]}:{loc}:image",
        "work_id": row["work_id"],
        "lang": row["lang"],
        "kind": row.get("kind", ""),
        "title": row["title"],
        "edition": row["edition"],
        "source": rel,
        "raw_sha256": digest,
        "url": row["url"],
        "format": fmt,
        "member": None,
        "member_index": None,
        "page": None,
        "scanned": bool(scan),
    }
    if scan:
        record.update(
            member=scan["member"], member_index=scan["member_index"], page=scan["page"]
        )
    return record


def _segment(seg, text, last):
    if not isinstance(seg, dict) or any(
        k not in seg for k in ("start", "end", "text", "kind", "title")
    ):
        raise RowError("corrupt", "invalid segment")
    start, end, body = seg["start"], seg["end"], seg["text"]
    if (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
    ):
        raise RowError("corrupt", "invalid segment offsets")
    if (
        start < 0
        or start < last
        or end > len(text)
        or start >= end
        or not isinstance(body, str)
        or text[last:start].strip()
        or text[start:end] != body
    ):
        raise RowError("corrupt", "segment slice mismatch")
    if not isinstance(seg["kind"], str) or (
        seg["title"] is not None and not isinstance(seg["title"], str)
    ):
        raise RowError("corrupt", "invalid segment metadata")
    return start, end, body


def _default_splitter():
    try:
        from .segment import segment
    except Exception as e:
        raise RowError("corrupt", "splitter unavailable") from e
    return segment


def import_archive(archive, output, splitter=None):
    root = _archive(archive)
    out = _output(output, root)
    docs = os.path.join(out, "documents")
    reasons = {key: 0 for key in REASONS}
    outcomes = {"accepted": 0, "image": 0, "skipped": 0}
    totals = {"passages": 0, "images": 0, "needs_review": 0}
    totals["script_withheld"] = 0
    seen_src, split = set(), splitter

    def emit(fh, obj):
        fh.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")

    def audit(af, base, outcome, reason=None, detail="", **extra):
        record = dict(base)
        record.update(
            {
                "type": "row",
                "outcome": outcome,
                "reason": reason,
                "detail": detail,
                **extra,
            }
        )
        if reason:
            reasons["duplicates" if reason == "duplicate" else reason] += 1
        totals["script_withheld"] += len(base.get("withheld", []))
        outcomes[outcome] += 1
        emit(af, record)

    manifest_path, _ = _file(root, "manifest.jsonl")
    try:
        manifest = os.fdopen(
            os.open(manifest_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)), "rb"
        )
    except OSError as e:
        raise AcquisitionError("cannot open manifest") from e
    with manifest:
        raw_manifest = manifest.read(MAX_MANIFEST + 1)
    truncated = len(raw_manifest) > MAX_MANIFEST
    raw_manifest = raw_manifest[:MAX_MANIFEST]
    lines = raw_manifest.splitlines()
    if len(lines) > MAX_ROWS:
        lines, truncated = lines[:MAX_ROWS], True
    if truncated:
        raise AcquisitionError("manifest exceeds size or row limit")
    manifest_digest = _sha(raw_manifest)
    rows = len(lines)
    with (
        _new(os.path.join(out, "audit.jsonl")) as af,
        _new(os.path.join(out, "passages.jsonl")) as pf,
        _new(os.path.join(out, "images.jsonl")) as imf,
    ):
        for index, raw_line in enumerate(lines):
            base = {"index": index, "verified": False, "review_required": True}
            if len(raw_line) > MAX_LINE:
                audit(af, base, "skipped", "index", "manifest line too long")
                continue
            try:
                line = raw_line.decode("utf-8")
                if not line.strip():
                    raise ValueError("blank line")
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("not an object")
            except (UnicodeDecodeError, ValueError, json.JSONDecodeError):
                audit(af, base, "skipped", "index", "invalid manifest line")
                continue
            base.update(
                {
                    k: row.get(k)
                    for k in (
                        *FIELDS,
                        "references",
                        "parent_url",
                        "source",
                        "text_status",
                    )
                }
            )
            try:
                derived = _derived(root, row.get("derived_markdown"))
                if derived:
                    base.update(derived_markdown=derived, review_required=True)
                if row.get("status") != "ok":
                    raise RowError("non-ok", "status=" + str(row.get("status")))
                for key in (
                    "url",
                    "lang",
                    "work_id",
                    "title",
                    "edition",
                    "format",
                    "status",
                    "path",
                    "sha256",
                ):
                    if not isinstance(row.get(key), str):
                        raise RowError("index", "missing or invalid field: " + key)
                if "kind" in row and not isinstance(row["kind"], str):
                    raise RowError("index", "invalid field: kind")
                if row.get("kind") == "index":
                    raise RowError("index", "navigation page")
                if row["lang"] not in ALLOWED_LANGS:
                    raise RowError("unsupported", "language=" + row["lang"])
                fmt, digest, rel = (
                    row["format"].strip().lower(),
                    row["sha256"],
                    row["path"],
                )
                if fmt not in TEXT_FORMATS | {"zip"} | IMAGE_FORMATS:
                    raise RowError("unsupported", "format=" + row["format"])
                if not HEX.match(digest):
                    raise RowError("corrupt", "invalid sha256")
                parts = _parts(rel)
                if (
                    len(parts) != 2
                    or parts[0] != "blobs"
                    or parts[1] != f"{digest}.{fmt}"
                ):
                    raise RowError(
                        "corrupt", "path does not match blobs/<sha256>.<format>"
                    )
                if not row["url"].strip():
                    raise RowError("index", "missing URL")
                if not row["work_id"].strip():
                    row["work_id"] = "source-" + _sha(row["url"].encode())[:20]
                if not row["edition"].strip():
                    row["edition"] = (
                        ("reader-" + _sha(row["work_id"].encode())[:16])
                        if row.get("reader")
                        else ("unlabelled-" + digest[:16])
                    )
                for field in ("title", "edition", "work_id"):
                    if not simplified(row[field]):
                        row[field] = field + "-" + _sha(row[field].encode())[:16]
                        base.setdefault("withheld_metadata", []).append(field)
                base.update(
                    candidate_edition=row["edition"], candidate_work_id=row["work_id"]
                )
                source_key = (row["lang"], row["work_id"], row["edition"], digest, rel)
                if source_key in seen_src:
                    raise RowError("duplicate", "duplicate source row")
                raw = _read(root, rel, MAX_PDF if fmt == "pdf" else MAX_SRC)
                if _sha(raw) != digest:
                    raise RowError("corrupt", "sha256 mismatch")
                if fmt in IMAGE_FORMATS:
                    images, row_passages, row_docs = (
                        [_image(row, fmt, rel, digest)],
                        [],
                        {},
                    )
                else:
                    skipped = []
                    if fmt == "zip":
                        base["unsupported_members"] = skipped
                    units, scans = _units(fmt, raw, skipped, base)
                    images = [_image(row, fmt, rel, digest, scan) for scan in scans]
                    text_units, total_chars = [], 0
                    for unit in units:
                        if not unit["text"].strip():
                            continue
                        total_chars += len(unit["text"])
                        if total_chars > MAX_ROW:
                            raise RowError("corrupt", "row text too large")
                        text_units.append(unit)
                    if not text_units and not images:
                        raise RowError("empty", "no extractable text or images")
                    row_passages, row_docs = [], {}
                    if text_units and split is None:
                        split = _default_splitter()
                    for unit in text_units:
                        text = unit["text"]
                        doc_digest = _sha(text.encode("utf-8"))
                        # Hold changed script spans without converting a single character.
                        # Spaces retain the exact offsets of adjacent safe passages.
                        unit_start = len(row_passages)
                        withheld = []
                        base_id = f"{_key(row['lang'])}:{_key(row['work_id'])}:{_key(row['edition'])}:{digest}:{_sha(rel.encode())[:16]}:{_locator(unit)}"
                        try:
                            iterator = iter(split(text))
                        except Exception as e:
                            raise RowError("corrupt", "splitter failed") from e
                        last, count = 0, 0
                        try:
                            for seq, seg in enumerate(iterator):
                                if (
                                    len(row_passages) + len(base.get("withheld", []))
                                    >= MAX_PASS
                                ):
                                    raise RowError("corrupt", "too many passages")
                                start, end, body = _segment(seg, text, last)
                                last = end
                                count += 1
                                if not simplified(body):
                                    withheld.append((start, end))
                                    base.setdefault("withheld", []).append(
                                        dict(
                                            locator=_locator(unit),
                                            start=start,
                                            end=end,
                                            extraction_sha256=doc_digest,
                                            sha256=_sha(body.encode()),
                                        )
                                    )
                                    continue
                                title = seg["title"] or row["title"]
                                if not simplified(title):
                                    title = row["title"]
                                row_passages.append(
                                    {
                                        "passage_id": f"{base_id}:{seq}:{start}-{end}",
                                        "work_id": row["work_id"],
                                        "lang": row["lang"],
                                        "verified": False,
                                        "review_required": True,
                                        "text_status": row.get("text_status"),
                                        "missing_glyphs": body.count("\ufffc"),
                                        "chapter_id": f"{_key(row['lang'])}:{_key(row['work_id'])}:{_key(row['edition'])}:{_key(title)}",
                                        "title": title,
                                        "edition": row["edition"],
                                        "source": rel,
                                        "source_sha256": doc_digest,
                                        "start_offset": start,
                                        "end_offset": end,
                                        "text": body,
                                        "kind": seg["kind"],
                                        "raw_sha256": digest,
                                        "url": row["url"],
                                        "member": unit["member"],
                                        "member_index": unit["member_index"],
                                        "page": unit["page"],
                                    }
                                )
                        except RowError:
                            raise
                        except Exception as e:
                            raise RowError("corrupt", "splitter failed") from e
                        if not count:
                            raise RowError("empty", "splitter produced no passages")
                        if text[last:].strip():
                            raise RowError("corrupt", "splitter dropped source text")
                        if len(row_passages) > unit_start:
                            if withheld:
                                projected = []
                                cursor = 0
                                for a, b in withheld:
                                    projected.extend([text[cursor:a], " " * (b - a)])
                                    cursor = b
                                projected.append(text[cursor:])
                                text = "".join(projected)
                                doc_digest = _sha(text.encode("utf-8"))
                                for passage in row_passages[unit_start:]:
                                    passage["extraction_sha256"] = passage[
                                        "source_sha256"
                                    ]
                                    passage["source_sha256"] = doc_digest
                                    passage["projected"] = True
                            row_docs[doc_digest] = text
                    if not row_passages and not images:
                        raise RowError("unsupported", "all spans held by script check")
                for doc_digest, text in row_docs.items():
                    _doc_out(docs, doc_digest, text)
                for passage in row_passages:
                    emit(pf, passage)
                for image in images:
                    emit(imf, image)
                seen_src.add(source_key)
                totals["passages"] += len(row_passages)
                totals["images"] += len(images)
                extra = {
                    "passages": len(row_passages),
                    "images": len(images),
                    "documents": sorted(row_docs),
                }
                if derived:
                    totals["needs_review"] += 1
                    extra.update(
                        needs_review=True,
                        review_required=True,
                        derived_markdown=derived,
                    )
                audit(af, base, "accepted" if row_passages else "image", **extra)
            except RowError as e:
                audit(af, base, "skipped", e.reason, e.detail)
            except AcquisitionError:
                raise
            except Exception as e:
                audit(af, base, "skipped", "corrupt", type(e).__name__)
        emit(
            af,
            {
                "type": "summary",
                "manifest_sha256": manifest_digest,
                "script_withheld": totals["script_withheld"],
                "rows": rows,
                "outcomes": outcomes,
                "reasons": reasons,
                "counts": reasons,
                "passages": totals["passages"],
                "images": totals["images"],
                "needs_review": totals["needs_review"],
                "truncated": truncated,
            },
        )
    return {
        "rows": rows,
        "reasons": reasons,
        "counts": reasons,
        "outcomes": outcomes,
        **totals,
    }


def review(archive, output, phrase, lang=None, limit=5):
    """Offline literal matches for manual review. No retrieval or memory writes."""
    if (
        not validated(phrase)
        or (lang is not None and lang not in ALLOWED_LANGS)
        or not 1 <= limit <= 20
    ):
        raise AcquisitionError("Invalid phrase, language or limit")
    root = _archive(archive)
    if os.path.islink(output):
        raise AcquisitionError("Invalid candidate root")
    folder = os.path.realpath(output)
    manifest = {
        r["url"]: r
        for r in map(
            json.loads, _read(root, "manifest.jsonl", MAX_MANIFEST).splitlines()
        )
        if r.get("status") == "ok"
    }
    wanted = " ".join(phrase.casefold().split())
    path, _ = _file(folder, "passages.jsonl")
    seen = set()
    hits = []
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as records:
        while line := records.readline(MAX_LINE + 1):
            if len(line) > MAX_LINE:
                raise AcquisitionError("Oversized review record")
            p = json.loads(line)
            if (
                p["url"] in seen
                or p.get("lang") not in ALLOWED_LANGS
                or (lang and p["lang"] != lang)
            ):
                continue
            if wanted not in " ".join(p["text"].casefold().split()):
                continue
            if (
                p.get("verified") is not False
                or p.get("review_required") is not True
                or any(
                    not simplified(p[k])
                    for k in ("title", "text", "edition", "work_id")
                )
            ):
                raise AcquisitionError("Invalid review record")
            src = manifest.get(p["url"])
            if not src or (src["lang"], src["path"], src["sha256"]) != (
                p["lang"],
                p["source"],
                p["raw_sha256"],
            ):
                raise AcquisitionError("Source manifest mismatch")
            raw = _read(
                root, p["source"], MAX_PDF if src["format"] == "pdf" else MAX_SRC
            )
            if _sha(raw) != src["sha256"]:
                raise AcquisitionError("Raw checksum mismatch")
            digest = p["source_sha256"]
            if not HEX.fullmatch(digest):
                raise AcquisitionError("Invalid document digest")
            blob = _read(folder, "documents/" + digest + ".txt", 4 * MAX_TEXT)
            text = blob.decode()
            a, b = p["start_offset"], p["end_offset"]
            if (
                _sha(blob) != digest
                or type(a) is not int
                or type(b) is not int
                or not 0 <= a < b <= len(text)
                or text[a:b] != p["text"]
            ):
                raise AcquisitionError("Document mismatch")
            hits.append({**p, "purpose": "review_only"})
            seen.add(p["url"])
            if len(hits) >= limit:
                break
    return hits


def main(argv=None):
    parser = argparse.ArgumentParser(description="Private offline archive importer")
    parser.add_argument("--archive", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--review",
        help="Review exact phrase matches in an existing projection without writing",
    )
    parser.add_argument("--lang", choices=sorted(ALLOWED_LANGS))
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args(argv)
    try:
        if args.review is not None:
            print(
                json.dumps(
                    review(
                        args.archive, args.output, args.review, args.lang, args.limit
                    ),
                    ensure_ascii=False,
                )
            )
        else:
            print(json.dumps(import_archive(args.archive, args.output)))
    except (AcquisitionError, RowError, ValueError, KeyError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
