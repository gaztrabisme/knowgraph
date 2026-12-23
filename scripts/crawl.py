"""Private archive of public Study Partner sources. Offline unless --online."""

from __future__ import annotations

import argparse
import collections
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit, urljoin, unquote
from urllib.robotparser import RobotFileParser
from zipfile import ZipFile, BadZipFile
import io

import requests
from bs4 import BeautifulSoup

DOCS = Path.home() / "Documents"
ROOT = (
    Path(os.environ.get("KNOWGRAPH_HOME", DOCS / "Study/knowgraph-data")).expanduser()
    / "acquisition"
)
SEPT = DOCS / "Codex/2026-09-28/i-x20"
MAY = DOCS / "Study/Falun/teachings/vi"
RETRY = DOCS / "Work/tools/knowledge-base/data/philosophy-sources/hong-ngam"
LANGS = {"en": "en", "vi": "vi", "gb": "zh-Hans"}
SITES = {f"{key}.falundafa.org": value for key, value in LANGS.items()}
MING = {"en.minghui.org": "en", "vn.minghui.org": "vi", "www.minghui.org": "zh-Hans"}
STATIC = {"media.falundafa.org", "package.minghui.org", "media4.minghui.org"}
UA = "KnowgraphArchive/1.0"
MEDIA = {
    "mp3",
    "ogg",
    "wav",
    "mp4",
    "webm",
    "m4v",
    "wma",
    "wmv",
    "mov",
    "flac",
    "m3u8",
    "m4a",
    "avi",
    "rm",
    "asf",
    "ra",
}
IMAGES = {"gif", "jpg", "jpeg", "png", "webp", "tif", "tiff", "bmp"}
INDEX = [
    "falun-dafa-books.html",
    "falun-dafa-recent-writings.html",
    "falun-dafa-video-audio.html",
    "falun-dafa-video-audio-9session.html",
    "falun-dafa-video-audio-sup.html",
    "",
]
MAX_BYTES = 300 * 1024**2


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def append_file(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("unsafe append destination")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW
    return os.fdopen(os.open(path, flags, 0o600), "a")


def atomic(path, data):
    temp = path.with_name("." + path.name + ".part")
    if temp.is_symlink() or path.is_symlink():
        raise ValueError("unsafe destination")
    with temp.open("wb") as f:
        f.write(data)
    temp.replace(path)


def clean(raw, base="", lang=None):
    """Exact origins only. Reject credentials, ports, alternate scripts and encoded traversal."""
    try:
        raw = raw.strip()
        if not raw or raw.startswith("#") or re.search(r"[\x00-\x1f\\]", raw):
            return ""
        u = urlsplit(urljoin(base, raw))
        host = u.netloc.lower()
        language = {**SITES, **MING}.get(host)
        if u.scheme not in ("http", "https") or not (host in STATIC or language):
            return ""
        if lang and language and language != lang:
            return ""
        decoded = unquote(unquote(u.path + "?" + u.query)).lower()
        if re.search(
            r"big[-_]?5|zh[-_]?hant|zh[-_]tw|traditional|/tw/|/cht/|\\|[\x00-\x1f]|%[0-9a-f]{2}|(?:^|/)\.\.(?:/|$)",
            decoded,
        ):
            return ""
        return u._replace(scheme="https", netloc=host, fragment="").geturl()
    except (ValueError, AttributeError):
        return ""


def fmt(url):
    suffix = Path(urlsplit(url).path).suffix.lstrip(".").lower()
    if suffix in {"html", "htm", "php", "aspx", "asp", ""}:
        return "html"
    return (
        suffix
        if suffix
        in IMAGES | MEDIA | {"zip", "pdf", "md", "doc", "docx", "epub", "rtf", "txt"}
        else "other"
    )


def inspect_bytes(data, kind):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("empty or oversized")
    if kind == "html":
        if not re.search(
            rb"<(?:html|body|div|p|article|h1|!doctype)\b", data[:65536], re.I
        ):
            raise ValueError("invalid HTML")
        soup = BeautifulSoup(data, "html.parser")
        body = (
            soup.select_one(
                "article, .article-body, .article-content, .content, #article-content"
            )
            or soup.body
            or soup
        )
        for tag in body.select("nav,script,style,footer,header"):
            tag.decompose()
        chars = len(re.sub(r"\s+", "", body.get_text(" ", strip=True)))
        return ("short_or_shell" if chars < 300 else "needs_review", chars)
    if kind == "md":
        return "derived_review", len(data.decode("utf-8").split("---", 2)[-1].strip())
    if kind == "pdf" and not data.lstrip().startswith(b"%PDF-"):
        raise ValueError("invalid PDF")
    if kind in {"zip", "docx", "epub"}:
        try:
            with ZipFile(io.BytesIO(data)) as z:
                if not z.infolist():
                    raise ValueError("empty ZIP")
        except BadZipFile as exc:
            raise ValueError("invalid ZIP") from exc
    if kind in IMAGES and not data.startswith(
        (b"GIF8", b"\xff\xd8\xff", b"\x89PNG", b"RIFF", b"BM", b"II*", b"MM\x00*")
    ):
        raise ValueError("invalid image")
    if kind in {"doc", "txt", "rtf"} and re.search(
        rb"<(?:html|!doctype)\b", data[:512], re.I
    ):
        raise ValueError("document returned HTML")
    return ("image" if kind in IMAGES else "needs_extraction", None)


def linked_article(url, lang, kind, parent):
    if urlsplit(url).hostname not in MING or fmt(url) != "html":
        return True
    u = urlsplit(clean(parent, lang=lang))
    if u.hostname not in SITES:
        return False
    if kind == "writing":
        return u.path == "/falun-dafa-recent-writings.html"
    return kind == "chapter" and scoped(u.geturl(), lang, "book")


class Archive:
    def __init__(self, root):
        self.root = root
        if root.is_symlink():
            raise ValueError("unsafe archive directory")
        root.mkdir(parents=True, exist_ok=True)
        (root / "blobs").mkdir(exist_ok=True)
        if root.is_symlink() or (root / "blobs").is_symlink():
            raise ValueError("unsafe archive directory")
        self.file = root / "manifest.jsonl"
        if self.file.is_symlink():
            raise ValueError("unsafe manifest")
        self.rows = {}
        self.errors = []
        self.historical = []
        if self.file.is_file():
            for line in self.file.read_text().splitlines():
                row = json.loads(line)
                if (
                    row["lang"] not in LANGS.values()
                    or clean(row["url"], lang=row["lang"]) != row["url"]
                ):
                    raise ValueError("unexpected manifest origin")
                if not scoped(row["url"], row["lang"], row["kind"]) or row[
                    "format"
                ] != fmt(row["url"]):
                    continue
                if not linked_article(
                    row["url"], row["lang"], row["kind"], row.get("parent_url", "")
                ):
                    continue
                self.rows[row["url"]] = row
                if row["status"] == "ok":
                    if not re.fullmatch("[0-9a-f]{64}", row["sha256"]):
                        raise ValueError("unexpected digest")
                    p = root / "blobs" / (row["sha256"] + "." + row["format"])
                    if (
                        p.parent != root / "blobs"
                        or str(p.relative_to(root)) != row["path"]
                    ):
                        raise ValueError("unexpected local path")
                    if (
                        not p.is_file()
                        or p.is_symlink()
                        or sha(p.read_bytes()) != row["sha256"]
                    ):
                        row.update(
                            status="pending",
                            reason="failed local digest",
                            path=None,
                            sha256=None,
                            bytes=0,
                        )

    def add(self, url, lang, kind, parent="", wid="", title="", edition="", depth=0):
        u = clean(url, parent, lang)
        if not u or lang not in LANGS.values():
            return
        if not scoped(u, lang, kind) or not linked_article(u, lang, kind, parent):
            return
        typ = fmt(u)
        if u not in self.rows:
            state = "catalog_only" if typ in MEDIA | {"other"} else "pending"
            self.rows[u] = dict(
                url=u,
                lang=lang,
                kind=kind,
                work_id=wid or sha(u.encode())[:20],
                title=title,
                edition=edition,
                parent_url=parent,
                status=state,
                source=None,
                sha256=None,
                bytes=0,
                path=None,
                format=typ,
                text_status=None,
                fetched_at=None,
                reason="",
                depth=depth,
                references=[],
            )
        row = self.rows[u]
        ref = dict(
            parent_url=parent, work_id=wid, title=title, edition=edition, kind=kind
        )
        if parent and ref not in row["references"]:
            row["references"].append(ref)
        return row

    def store(self, row, data, source, stamp=None):
        typ = row["format"]
        status, chars = inspect_bytes(data, typ)
        digest = sha(data)
        rel = "blobs/" + digest + "." + typ
        target = self.root / rel
        if target.is_symlink():
            raise ValueError("unsafe blob")
        if not target.exists() or sha(target.read_bytes()) != digest:
            atomic(target, data)
        row.update(
            status="ok",
            source=source,
            sha256=digest,
            bytes=len(data),
            path=rel,
            text_status=status,
            text_chars=chars,
            fetched_at=stamp,
            reason="",
        )

    def save(self):
        rows = sorted(self.rows.values(), key=lambda r: r["url"])

        def lines(items):
            return "".join(
                json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in items
            ).encode()

        atomic(self.file, lines(rows))
        coverage = []
        for entry in self.historical:
            variants = [self.rows[u] for u in entry["urls"] if u in self.rows]
            archived = [v for v in variants if v["status"] == "ok"]
            coverage.append(
                dict(
                    **entry,
                    archived=len(archived),
                    direct_body_review=any(
                        v["text_status"] == "needs_review" for v in archived
                    ),
                    alternative_markdown=any(
                        v.get("derived_markdown") for v in variants
                    ),
                    unresolved=[
                        v["url"]
                        for v in variants
                        if v["status"] in {"pending", "error", "blocked"}
                    ],
                )
            )
        atomic(self.root / "historical-coverage.jsonl", lines(coverage))
        atomic(self.root / "cache-audit.jsonl", lines(self.errors))
        atomic(
            self.root / "media.jsonl",
            lines(m for row in rows for m in row.get("media_catalog", [])),
        )
        atomic(
            self.root / "text-review.jsonl",
            lines(
                {
                    k: r.get(k)
                    for k in (
                        "url",
                        "lang",
                        "kind",
                        "work_id",
                        "status",
                        "source",
                        "path",
                        "sha256",
                        "text_chars",
                        "text_status",
                        "proxy_recorded",
                        "derived_markdown",
                    )
                }
                for r in rows
                if r.get("derived_markdown") or r.get("text_status") == "short_or_shell"
            ),
        )
        totals = {
            k: dict(collections.Counter(r[k] for r in rows))
            for k in ("status", "lang", "kind", "format")
        }
        totals.update(
            updated_at=now(),
            urls=len(rows),
            ok_by_lang=dict(
                collections.Counter(r["lang"] for r in rows if r["status"] == "ok")
            ),
            unique_ok_digests=len({r["sha256"] for r in rows if r["status"] == "ok"}),
            cache_issues=len(self.errors),
        )
        atomic(self.root / "summary.json", json.dumps(totals, indent=2).encode())
        return totals

    def reuse(self, row, record, base, source, stamp):
        if (
            not row
            or not record.get("path")
            or not record.get("sha256")
            or row["status"] in {"ok", "catalog_only"}
        ):
            return
        path = (base / record["path"]).resolve()
        if (
            not path.is_relative_to(base.resolve())
            or not path.is_file()
            or path.stat().st_size > MAX_BYTES
        ):
            self.errors.append(
                dict(url=row["url"], issue="missing or invalid snapshot path")
            )
            return
        data = path.read_bytes()
        try:
            if sha(data) != record["sha256"]:
                raise ValueError("snapshot digest mismatch")
            self.store(row, data, source, stamp)
            row["cache_path"] = str(path.relative_to(base))
            row["proxy_recorded"] = urlsplit(
                record.get("final_url", "")
            ).hostname == "r.jina.ai" or bool(record.get("via_proxy"))
        except ValueError as exc:
            self.errors.append(dict(url=row["url"], issue=str(exc)))

    def snapshots(self):
        def load(name):
            return json.loads((SEPT / "work" / (name + ".json")).read_text())

        for host, lang in SITES.items():
            for page in INDEX:
                self.add("https://" + host + "/" + page, lang, "index")
        if (SEPT / "work/inventory.json").is_file():
            for name in (
                "staged_sources",
                "staged_support",
                "chapter_pages",
                "staged_writing_attachments",
                "html_assets",
            ):
                if not (SEPT / "work" / (name + ".json")).is_file():
                    continue
                doc = load(name)
                for item in doc["items"]:
                    lang = LANGS.get(item["language"])
                    if not lang:
                        continue
                    for rec in item.get("sources", item.get("pages", [item])):
                        parent = (
                            item.get("article_url")
                            or item.get("root_url")
                            or item.get("index_url", "")
                        )
                        kind = {
                            "staged_support": "support",
                            "chapter_pages": "chapter",
                            "staged_writing_attachments": "attachment",
                            "html_assets": "image",
                        }.get(name, item.get("kind", "asset"))
                        row = self.add(
                            rec["url"],
                            lang,
                            kind,
                            parent,
                            item.get("id", item.get("parent_id", "")),
                            item.get("title", item.get("work", "")),
                            item.get("edition", ""),
                        )
                        self.reuse(
                            row, rec, SEPT, "sept-cache", doc.get("generated_utc")
                        )
            inventory = load("inventory")
            for name in ("books", "writings"):
                for item in inventory[name]:
                    lang = LANGS.get(item["language"])
                    if not lang:
                        continue
                    for ed in item.get("editions", [item]):
                        self.historical.append(
                            dict(
                                lang=lang,
                                kind=name[:-1],
                                title=item["title"],
                                edition=ed.get("label", ""),
                                urls=[
                                    u
                                    for res in ed["resources"]
                                    if (u := clean(res["url"], lang=lang))
                                    and scoped(u, lang, name[:-1])
                                ],
                            )
                        )
                        for rec in ed["resources"]:
                            kind = (
                                "support"
                                if rec.get("role") == "supporting"
                                else name[:-1]
                            )
                            self.add(
                                rec["url"],
                                lang,
                                kind,
                                item["index_url"],
                                title=item["title"],
                                edition=ed.get("label", ""),
                            )
        retry = RETRY / "hong-ngam-retry.json"
        if retry.is_file():
            for rec in json.loads(retry.read_text()):
                row = self.add(
                    rec["source_url"],
                    "vi",
                    "book",
                    wid=rec["source_item_id"],
                    title=rec["title"],
                )
                self.reuse(
                    row, dict(rec, path=rec["file"]), RETRY, "hong-ngam-retry", None
                )
        # Markdown is a derived alternative, never the raw response for the URL.
        for group in ("jingwen", "hongyin", "zhuan-falun", "other"):
            for p in sorted((MAY / group).glob("*.md")):
                if p.is_symlink() or not p.resolve().is_relative_to(MAY.resolve()):
                    continue
                data = p.read_bytes()
                m = re.search(rb'^source_url: "([^"]+)"', data[:2048], re.M)
                if not m:
                    continue
                u = clean(m[1].decode(), lang="vi")
                if not u or (urlsplit(u).hostname in MING and u not in self.rows):
                    continue
                row = self.rows.get(u) or self.add(
                    u, "vi", "writing" if group == "jingwen" else "book"
                )
                if not row:
                    continue
                digest = sha(data)
                rel = "blobs/" + digest + ".md"
                dest = self.root / rel
                if dest.is_symlink():
                    raise ValueError("unsafe alternative")
                if not dest.exists() or sha(dest.read_bytes()) != digest:
                    atomic(dest, data)
                row["derived_markdown"] = {
                    "path": rel,
                    "source": "may-crawl",
                    "sha256": digest,
                    "bytes": len(data),
                    "text_status": "derived_review",
                    "source_path": str(p.relative_to(MAY)),
                }


class Denied(Exception):
    pass


class Web:
    """Single synchronous connection flow with per-origin robots and spacing."""

    def __init__(self, root, interval=1.5):
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers.update({"User-Agent": UA})
        self.rules = {}
        self.delay = collections.defaultdict(lambda: max(1.5, interval))
        self.last = {}
        self.log = root / "network.jsonl"
        self.robots = root / "robots"
        if self.robots.is_symlink() or self.log.is_symlink():
            raise ValueError("unsafe network audit path")
        self.robots.mkdir(exist_ok=True)
        self.calls = 0

    def record(self, url, state):
        with append_file(self.log) as f:
            f.write(json.dumps({"at": now(), "url": url, "state": state}) + "\n")

    def get(self, url, cap):
        host = urlsplit(url).hostname
        for attempt in range(2):
            wait = self.last.get(host, 0) + self.delay[host] - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.session.cookies.clear()
            self.calls += 1
            try:
                with self.session.get(
                    url, allow_redirects=False, stream=True, timeout=(6, 12)
                ) as r:
                    code = r.status_code
                    self.record(url, code)
                    if code in (429, 500, 502, 503, 504):
                        retry = r.headers.get("Retry-After", "")
                        if retry and not retry.isdigit() or int(retry or "0") > 60:
                            self.rules[host] = None
                            raise Denied("backoff until next run")
                        if attempt == 0:
                            time.sleep(max(4, int(retry or "0")))
                            continue
                        self.rules[host] = None
                        raise Denied(f"origin paused after HTTP {code}")
                    if code != 200:
                        return code, r.headers.get("Location", ""), b""
                    if int(r.headers.get("Content-Length", "0")) > cap:
                        raise ValueError("oversized response")
                    buf = bytearray()
                    for part in r.iter_content(65536):
                        if len(buf) + len(part) > cap:
                            raise ValueError("oversized response")
                        buf.extend(part)
                    return code, "", bytes(buf)
            except requests.RequestException as e:
                self.record(url, type(e).__name__)
                if attempt:
                    self.rules[host] = None
                    raise Denied("origin paused after " + type(e).__name__) from e
                time.sleep(4)
            finally:
                self.last[host] = time.monotonic()

    def check(self, u):
        host = urlsplit(u).hostname
        if host not in self.rules:
            self.rules[host] = None
            url = "https://" + host + "/robots.txt"
            code, _, data = self.get(url, 512 * 1024)
            if code in (404, 410):
                data = b""
            elif code != 200 or re.search(rb"<(?:html|!doctype)\b", data, re.I):
                raise Denied(f"robots unavailable ({code})")
            if self.robots.is_symlink():
                raise Denied("unsafe robots path")
            atomic(self.robots / (host + ".txt"), data)
            rules = RobotFileParser(url)
            rules.parse(data.decode("utf-8-sig", errors="replace").splitlines())
            rate = rules.request_rate(UA)
            self.delay[host] = max(
                self.delay[host],
                rules.crawl_delay(UA) or 0,
                rate.seconds / max(1, rate.requests) if rate else 0,
            )
            self.rules[host] = rules
        rules = self.rules[host]
        if rules is None or not rules.can_fetch(UA, u):
            raise Denied("robots or origin pause")

    def fetch(self, row):
        u = clean(row["url"], lang=row["lang"])
        if (
            not u
            or not scoped(u, row["lang"], row["kind"])
            or not linked_article(
                u, row["lang"], row["kind"], row.get("parent_url", "")
            )
            or row["format"] != fmt(u)
            or row["format"] in MEDIA | {"other", "md"}
        ):
            raise Denied("unsupported URL")
        original = urlsplit(u).netloc
        for _ in range(4):
            self.check(u)
            cap = MAX_BYTES if row["format"] in ("pdf", "zip") else 20 * 1024**2
            code, location, data = self.get(u, cap)
            if code == 200:
                return u, data
            if code not in (301, 302, 303, 307, 308):
                raise ValueError(f"HTTP {code}")
            dest = clean(location, u, row["lang"])
            if (
                not dest
                or not scoped(dest, row["lang"], row["kind"])
                or urlsplit(dest).netloc != original
                or fmt(dest) != row["format"]
                or ((original in MING or row.get("reader")) and dest != u)
            ):
                raise Denied("redirect outside original scope")
            u = dest
        raise Denied("redirect limit")


def crawl(a, limit=0, refresh=False, retry=False, paused=()):
    web = Web(a.root)
    web.rules.update({origin: None for origin in paused})
    states = {"pending", "error", "blocked"} if retry else {"pending"}
    attempted = set()
    if refresh:
        for r in a.rows.values():
            if r["kind"] == "index":
                r["refresh"] = True

    def priority(r):
        return (
            0
            if r["kind"] == "index"
            else 1
            if r["format"] == "html"
            else 2
            if r["format"] in {"zip", "pdf"}
            else 3,
            r["depth"],
            r["url"],
        )

    while True:
        queue = sorted(
            (
                r
                for r in a.rows.values()
                if (r["status"] in states or r.get("refresh"))
                and r["url"] not in attempted
            ),
            key=priority,
        )
        if not queue:
            break
        for row in queue:
            if limit and len(attempted) >= limit:
                return
            attempted.add(row["url"])
            row.pop("refresh", None)
            try:
                final, body = web.fetch(row)
                a.store(row, body, "direct", now())
                row["final_url"] = final
            except (Denied, ValueError, requests.RequestException) as exc:
                if row["status"] != "ok":
                    row["status"] = "blocked" if isinstance(exc, Denied) else "error"
                row["reason"] = str(exc)[:160]
            if len(attempted) % 10 == 0 or row["kind"] == "index":
                print(
                    now(),
                    len(attempted),
                    web.calls,
                    row["url"],
                    row["status"],
                    row["reason"],
                    flush=True,
                )
                a.save()
        discover(a)


def scoped(url, lang, kind):
    u = urlsplit(url)
    path = unquote(u.path).lower()
    host = u.hostname
    typ = fmt(url)
    if host in MING:
        if MING[host] != lang:
            return False
        if typ == "html":
            return kind in ("writing", "chapter") and bool(
                re.match(r"^/(?:html/articles/|mh/articles/|news/)", path)
                or (
                    host == "vn.minghui.org"
                    and re.fullmatch(r"/jw/kinh_van_[0-9]{8}\.html", path)
                )
            )
        return typ in IMAGES | {"pdf", "zip"} and kind in (
            "image",
            "writing",
            "attachment",
            "support",
            "book",
            "chapter",
            "asset",
        )
    if host == "media4.minghui.org":
        return typ in MEDIA and kind == "media"
    if host == "package.minghui.org":
        return lang == "zh-Hans" and path.startswith("/jw/") and typ in ("zip", "pdf")
    if host == "media.falundafa.org":
        return typ in MEDIA | IMAGES | {"pdf", "zip"} and "traditional" not in path
    if host not in SITES or SITES[host] != lang:
        return False
    if kind == "index":
        return path.lstrip("/") in INDEX
    if typ in IMAGES or typ in MEDIA:
        return True
    return path.startswith(
        ("/eng/", "/book/", "/lectures/", "/articles/", "/chigb/", "/note/")
    )


def discover(a):
    """Only authored index links, book descendants, embedded images and publication files."""
    for row in list(a.rows.values()):
        if (
            row["format"] != "html"
            or row["status"] != "ok"
            or row.get("scanned_sha") == row["sha256"]
            and row.get("scan_protocol") == 2
        ):
            continue
        parent = row["url"]
        lang = row["lang"]
        source_url = row.get("final_url", parent)
        host = urlsplit(parent).hostname
        html = (a.root / row["path"]).read_bytes()
        soup = BeautifulSoup(html, "html.parser")
        index = row["kind"] == "index"
        row["media_catalog"] = []
        for control in soup.select("[data-video-id]"):
            row["media_catalog"].append(
                dict(
                    lang=lang,
                    page=parent,
                    video_id=control["data-video-id"],
                    title=control.get("data-video-title", ""),
                    status="catalog_only",
                )
            )
            thumbnail = control.get("data-thumbnail")
            if thumbnail and fmt(thumbnail) in IMAGES:
                a.add(
                    thumbnail,
                    lang,
                    "image",
                    parent,
                    row["work_id"],
                    depth=row["depth"] + 1,
                )
        for tag in soup.select("a[href],img[src],source[src],audio[src],video[src]"):
            ref = tag.get("href") or tag.get("src")
            target = clean(ref, source_url, lang)
            if not target or target == parent:
                continue
            typ = fmt(target)
            target_host = urlsplit(target).hostname
            path = urlsplit(target).path
            title, edition, wid = row["title"], row["edition"], row["work_id"]
            if typ in MEDIA or tag.name in ("source", "audio", "video"):
                if typ not in MEDIA:
                    continue
                kind = "media"
                row["media_catalog"].append(
                    dict(
                        lang=lang,
                        page=parent,
                        url=target,
                        title=tag.get_text(" ", strip=True)[:200],
                        status="catalog_only",
                    )
                )
            elif typ in IMAGES:
                kind = "image"
                if (
                    host in MING
                    and not tag.find_parent(["article", "main"])
                    and not tag.find_parent(
                        class_=re.compile(r"article|content|wendang|body")
                    )
                ):
                    continue
            elif index:
                box = tag.find_parent(class_="row-book")
                if "video-audio" in parent:
                    continue
                if not box and "/articles/" not in path and target_host not in MING:
                    continue
                kind = "book" if "books.html" in parent else "writing"
                name = box.select_one("h3") if box else None
                detail = tag.find_parent(class_="row")
                ed = detail.select_one("h4") if detail else None
                title = (name or tag).get_text(" ", strip=True)[:250]
                edition = ed.get_text(" ", strip=True)[:200] if ed else ""
                wid = sha((lang + "|" + title + "|" + edition).encode())[:20]
            elif host in MING:
                if typ not in {"zip", "pdf"} or target_host not in (
                    host,
                    "package.minghui.org",
                ):
                    continue
                if not tag.find_parent(["article", "main"]) and not tag.find_parent(
                    class_=re.compile(r"article|content|wendang|body")
                ):
                    continue
                kind = "attachment"
            elif typ == "html":
                if row["kind"] not in ("book", "chapter") or row["depth"] >= 8:
                    continue
                if target_host in MING and (row["kind"] != "book" or row["depth"] > 1):
                    continue
                if target_host != host and target_host not in MING:
                    continue
                kind = "chapter"
            elif typ in {"pdf", "zip", "txt", "rtf", "doc", "docx", "epub"}:
                if target_host in MING:
                    continue
                kind = "attachment"
            else:
                continue
            child = a.add(
                target, lang, kind, parent, wid, title, edition, row["depth"] + 1
            )
            if child and kind == "media":
                child.update(status="catalog_only", reason="audio/video URL only")
        row["scanned_sha"] = row["sha256"]
        row["scan_protocol"] = 2


# The four official image readers use numbered forward links. Never synthesize
# a URL from a page number or follow a reader link into a different book.
READERS = {
    "III": ("/chigb/hy3_", "/chigb/hy3pic/"),
    "IV": ("/chigb/hy4/hy4-", "/chigb/hy4/images/"),
    "V": ("/chigb/hy5/gb/web-20190617/hy5-", "/chigb/hy5/gb/web-20190617/images/"),
    "VI": ("/chigb/hy6/hy6-", "/chigb/hy6/images/"),
}
READER_LIMIT = 2400


def reader_page(url):
    u = urlsplit(url)
    if u.netloc != "gb.falundafa.org" or u.scheme != "https" or u.query:
        return None
    for key, (prefix, _) in READERS.items():
        match = re.fullmatch(re.escape(prefix) + r"([0-9]{2,4})\.htm", u.path)
        if match and int(match[1]) > 0:
            return key, int(match[1])
    return None


def reader_links(row, data):
    key, page = reader_page(row["url"])
    soup = BeautifulSoup(data, "html.parser")
    targets = {}
    unmatched = set()
    for tag in soup.select("a[href],img[src]"):
        url = clean(tag.get("src") or tag.get("href"), row["url"], "zh-Hans")
        if not url:
            continue
        u = urlsplit(url)
        linked = reader_page(url)
        if tag.name == "a" and linked == (key, page + 1):
            targets[url] = "chapter"
        elif (
            tag.name == "img"
            and u.netloc == "gb.falundafa.org"
            and not u.query
            and re.fullmatch(
                re.escape(READERS[key][1]) + r"[A-Za-z0-9._-]+\.(?i:png|gif|jpe?g)",
                u.path,
            )
        ):
            targets[url] = "image"
        elif tag.name == "a" and (not linked or linked[0] != key or linked[1] > page):
            unmatched.add(url)
        elif tag.name == "img" and Path(u.path).name.lower() not in {
            "1pix.gif",
            "up.gif",
            "left.gif",
            "right.gif",
            "down.gif",
        }:
            unmatched.add(url)
    return targets, sorted(unmatched)


def continue_readers(base, *, online=False, limit=READER_LIMIT, retry=False, paused=()):
    if not 1 <= limit <= READER_LIMIT:
        raise ValueError("invalid continuation request bound")
    if any(r["status"] == "pending" for r in base.rows.values()):
        raise ValueError("finish primary inventory first")
    root = base.root / "reader-pages"
    if root.is_symlink():
        raise ValueError("unsafe reader archive")
    root.mkdir(mode=0o700, exist_ok=True)
    lock = append_file(root / ".archive.lock")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    archive = Archive(root)
    queue = collections.deque()
    visited = set()
    attempts = 0
    for key in READERS:
        sources = [
            (page[1], r["url"])
            for r in base.rows.values()
            if r["status"] == "ok"
            and (page := reader_page(r["url"]))
            and page[0] == key
        ]
        if not sources:
            raise ValueError("missing archived reader source")
        _, url = max(sources)
        src = base.rows[url]
        if src["lang"] != "zh-Hans" or src["kind"] not in {"book", "chapter"}:
            raise ValueError("untrusted reader seed")
        seed = archive.add(
            url,
            "zh-Hans",
            "chapter",
            src["parent_url"],
            src["work_id"],
            src["title"],
            src["edition"],
            src["depth"],
        )
        archive.store(
            seed,
            (base.root / src["path"]).read_bytes(),
            "primary-inventory",
            src["fetched_at"],
        )
        seed["reader"] = key
        queue.append(seed)
    web = Web(root) if online else None
    if web:
        web.rules.update({origin: None for origin in paused})
    eligible = {"pending", "error", "blocked"} if retry else {"pending"}

    def checkpoint():
        archive.save()
        progress = {}
        for key in READERS:
            group = [r for r in archive.rows.values() if r.get("reader") == key]
            pages = [
                reader_page(r["url"])[1]
                for r in group
                if r["kind"] == "chapter" and r["status"] == "ok"
            ]
            progress[key] = {
                "last_observed_page": max(pages),
                "pages_including_seed": len(pages),
                "images": sum(
                    r["kind"] == "image" and r["status"] == "ok" for r in group
                ),
                "status": dict(collections.Counter(r["status"] for r in group)),
            }
        atomic(
            root / "progress.json",
            json.dumps(
                {"at": now(), "attempts_this_run": attempts, "chains": progress},
                indent=2,
            ).encode(),
        )
        print(now(), attempts, progress, flush=True)

    try:
        while queue:
            row = queue.popleft()
            if row["url"] in visited:
                continue
            visited.add(row["url"])
            if row["status"] in eligible and web and attempts < limit:
                attempts += 1
                try:
                    final, raw = web.fetch(row)
                    archive.store(row, raw, "direct", now())
                    row["final_url"] = final
                except (Denied, ValueError, requests.RequestException) as exc:
                    row.update(
                        status="blocked" if isinstance(exc, Denied) else "error",
                        reason=str(exc)[:160],
                    )
                if attempts % 10 == 0:
                    checkpoint()
            if row["status"] != "ok" or row["kind"] != "chapter":
                continue
            targets, unmatched = reader_links(
                row, (archive.root / row["path"]).read_bytes()
            )
            row["unmatched_links"] = unmatched
            row["linked_images"] = [
                url for url, kind in targets.items() if kind == "image"
            ]
            row["next_pages"] = [
                url for url, kind in targets.items() if kind == "chapter"
            ]
            for target, kind in targets.items():
                if target in base.rows and base.rows[target]["status"] == "ok":
                    continue
                child = archive.add(
                    target,
                    "zh-Hans",
                    kind,
                    row["url"],
                    row["work_id"],
                    row["title"],
                    row["edition"],
                    row["depth"] + 1,
                )
                if not child or child["kind"] != kind:
                    raise ValueError("reader link failed scope checks")
                child["reader"] = row["reader"]
                queue.append(child)
    finally:
        checkpoint()
        lock.close()
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--online",
        action="store_true",
        help="Permit direct HTTPS for missing public resources",
    )
    parser.add_argument(
        "--refresh-index", action="store_true", help="Refresh all official entry pages"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Maximum queued URL attempts, zero runs to exhaustion",
    )
    parser.add_argument(
        "--retry",
        action="store_true",
        help="Retry errors and blocked URLs after manual review of network logs",
    )
    parser.add_argument(
        "--pause-origin",
        action="append",
        choices=sorted(set(SITES) | set(MING) | STATIC),
        default=[],
        help="Skip all requests to this host",
    )
    parser.add_argument(
        "--continue-readers",
        action="store_true",
        help="Resume only the four GB page readers into a separate archive",
    )
    args = parser.parse_args()
    os.umask(0o077)
    ROOT.mkdir(parents=True, exist_ok=True)
    if ROOT.is_symlink() or ROOT.parent.is_symlink():
        raise ValueError("unsafe data root")
    if args.continue_readers:
        if args.refresh_index:
            parser.error("reader continuation cannot refresh entry pages")
        continue_readers(
            Archive(ROOT),
            online=args.online,
            limit=args.limit or READER_LIMIT,
            retry=args.retry,
            paused=args.pause_origin,
        )
        return
    lock = append_file(ROOT / ".archive.lock")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    a = Archive(ROOT)
    a.snapshots()
    discover(a)
    print("inventory", a.save(), flush=True)
    if args.online:
        try:
            crawl(a, args.limit, args.refresh_index, args.retry, args.pause_origin)
        finally:
            print("summary", a.save(), flush=True)


if __name__ == "__main__":
    main()
