"""Offline crawl boundaries. All HTTP responses below are synthetic."""

import hashlib
from unittest.mock import Mock

import pytest

from scripts import crawl as c

EN = "https://en.falundafa.org"
GB = "https://gb.falundafa.org"
VI = "https://vi.falundafa.org"
BOOK = EN + "/eng/sample.html"


@pytest.mark.parametrize(
    "url",
    [
        "https://big5.falundafa.org/book",
        "https://big5.minghui.org/a",
        GB + "/chigb/zh-Hant/contents.html",
        GB + "/chigb/%62ig5/index.html",
        "https://localhost/",
        "file:///tmp/file",
        EN + ":8000/",
        "https://guest@en.falundafa.org/",
        EN + ".invalid/book",
        EN + "/eng/%252e%252e/example",
        EN + "/eng/\\localhost/",
        "http://127.0.0.1/test",
    ],
)
def test_exact_origins(url):
    assert not c.clean(url)


def test_inventory_dedupe_and_language(tmp_path):
    archive = c.Archive(tmp_path)
    assert not archive.add(GB + "/chigb/x.zip", "en", "book")
    assert not archive.add(GB + "/chigb/x.zip", "zh-Hant", "book")
    assert not archive.add(EN + "/form-book-feedback-us.php", "en", "book")
    r = archive.add(
        "http://en.falundafa.org/eng/sample.html#1", "en", "book", EN + "/", edition="A"
    )
    again = archive.add(BOOK, "en", "book", EN + "/", edition="B")
    assert r is again and len(r["references"]) == 2
    body = b"<html><p>Short</p></html>"
    c.inspect_bytes(body, "html")
    archive.store(r, body, "test", None)
    archive.save()
    reread = c.Archive(tmp_path).rows[BOOK]
    assert reread["status"] == "ok" and reread["text_status"] == "short_or_shell"
    (tmp_path / r["path"]).write_bytes(b"changed")
    assert c.Archive(tmp_path).rows[BOOK]["status"] == "pending"


def test_limited_discovery_and_media(tmp_path):
    a = c.Archive(tmp_path)
    r = a.add(EN + "/falun-dafa-recent-writings.html", "en", "index")
    c_html = b"""<html><div class="row-book"><h3>Public writing</h3>
      <a href="https://en.minghui.org/html/articles/2026/12/1/a.html">article</a>
      <a href="https://big5.minghui.org/html/articles/2026/b.html">other</a></div>
      <a href="https://invalid.example/book">other site</a>
      <audio src="https://media.falundafa.org/lecture.mp3"></audio></html>"""
    a.store(r, c_html, "test", None)
    c.discover(a)
    assert len(a.rows) == 3
    assert a.rows["https://media.falundafa.org/lecture.mp3"]["status"] == "catalog_only"
    art = a.rows["https://en.minghui.org/html/articles/2026/12/1/a.html"]
    a.store(
        art,
        b'<html><article><a href="/html/articles/2026/12/9/other.html">unrelated</a><a href="/print.pdf">edition</a></article></html>',
        "test",
    )
    c.discover(a)
    assert (
        len(a.rows) == 4
        and a.rows["https://en.minghui.org/print.pdf"]["kind"] == "attachment"
    )
    assert not any("big5" in url for url in a.rows)


@pytest.mark.parametrize(
    "body,typ",
    [
        (b"", "txt"),
        (b"plain", "html"),
        (b"login", "pdf"),
        (b"bad", "zip"),
        (b"html", "jpg"),
    ],
)
def test_invalid_bytes(body, typ):
    with pytest.raises(ValueError):
        c.inspect_bytes(body, typ)


def test_corrupt_or_traversing_cache_denied(tmp_path):
    archive = c.Archive(tmp_path / "archive")
    path = tmp_path / "old"
    path.mkdir()
    r = archive.add(BOOK, "en", "book")
    data = b"<html>body</html>"
    (path / "book").write_bytes(data)
    for rel in ("book", "../outside"):
        archive.reuse(r, dict(path=rel, sha256="bad"), path, "cache", None)
    assert r["status"] == "pending" and len(archive.errors) == 2
    archive.reuse(
        r,
        dict(path="book", sha256=hashlib.sha256(data).hexdigest()),
        path,
        "cache",
        None,
    )
    assert r["status"] == "ok"


def test_robots_and_redirects_fail_closed(tmp_path):
    a = c.Archive(tmp_path)
    row = a.add(BOOK, "en", "book")
    client = c.Web(tmp_path)
    assert client.session.trust_env is False
    client.get = Mock(return_value=(200, "", b"User-agent: *\nDisallow: /eng/\n"))
    with pytest.raises(c.Denied):
        client.fetch(row)
    assert client.get.call_count == 1
    for target in (
        "http://localhost/",
        "https://big5.falundafa.org/",
        EN + "/form-feedback.php",
    ):
        client.rules.clear()
        client.get = Mock(side_effect=[(404, "", b""), (302, target, b"")])
        with pytest.raises(c.Denied):
            client.fetch(row)
        assert client.get.call_count == 2


def test_catalog_never_fetches(tmp_path):
    a = c.Archive(tmp_path)
    r = a.add("https://media4.minghui.org/audio.mp3", "vi", "media")
    client = c.Web(tmp_path)
    client.get = Mock()
    with pytest.raises(c.Denied):
        client.fetch(r)
    client.get.assert_not_called()


def test_robots_unavailable(tmp_path):
    a = c.Archive(tmp_path)
    client = c.Web(tmp_path)
    client.get = Mock(return_value=(403, "", b""))
    for path in (BOOK, EN + "/eng/second.html"):
        with pytest.raises(c.Denied):
            client.fetch(a.add(path, "en", "book"))
    assert client.get.call_count == 1


@pytest.mark.parametrize(
    "name", ["robots", "manifest.jsonl", "network.jsonl", ".archive.lock"]
)
def test_no_symlink_audit_writes(tmp_path, name):
    dest = tmp_path / "target"
    if name == "robots":
        dest.mkdir()
    else:
        dest.write_text("")
    path = tmp_path / name
    path.symlink_to(dest)
    with pytest.raises(ValueError):
        if name == "manifest.jsonl":
            c.Archive(tmp_path)
        elif name == ".archive.lock":
            c.append_file(path)
        else:
            c.Web(tmp_path)


def test_minghui_requires_official_link(tmp_path):
    a = c.Archive(tmp_path)
    article = "https://en.minghui.org/html/articles/2020/1/1/page.html"
    assert not a.add(article, "en", "writing")
    assert not a.add(
        article, "en", "writing", "https://en.minghui.org/html/articles/arbitrary.html"
    )
    assert not a.add(article, "en", "writing", EN + "/")
    assert a.add(article, "en", "writing", EN + "/falun-dafa-recent-writings.html")


def test_official_reader_scope_and_links():
    src = GB + "/chigb/hy4/hy4-009.htm"
    targets, unmatched = c.reader_links(
        {"url": src},
        b"""<html>
        <a href="hy4-008.htm">back</a><a href="hy4-010.htm">next</a>
        <a href="hy4-043.htm">other</a><a href="../hy3_010.htm">other reader</a>
        <a href="https://example.test/secret">external</a>
        <img src="../up.gif"><img src="images/Page_A09.jpg"><img src="../other.jpg">
        </html>""",
    )
    assert targets == {
        GB + "/chigb/hy4/hy4-010.htm": "chapter",
        GB + "/chigb/hy4/images/Page_A09.jpg": "image",
    }
    assert len(unmatched) == 3
    assert c.reader_page(GB + "/chigb/hy6/hy6-09.htm") == ("VI", 9)
    assert c.reader_page(EN + "/chigb/hy6/hy6-09.htm") is None


def test_reader_bounded_resume_preserves_primary(tmp_path, monkeypatch):
    a = c.Archive(tmp_path)
    for name, (prefix, folder) in c.READERS.items():
        row = a.add(
            GB + prefix + "009.htm", "zh-Hans", "chapter", GB + "/falun-dafa-books.html"
        )
        page = f'<html><a href="{GB}{prefix}010.htm">next</a><img src="{GB}{folder}image.png"></html>'
        a.store(row, page.encode(), "fixture")
    a.save()
    before = a.file.read_bytes()
    calls = []

    def fetch(self, row):
        calls.append(row["url"])
        return row["url"], b"<html>End</html>" if row[
            "kind"
        ] == "chapter" else b"\\x89PNG more".decode("unicode_escape").encode("latin1")

    monkeypatch.setattr(c.Web, "fetch", fetch)
    with pytest.raises(ValueError):
        c.continue_readers(a, limit=c.READER_LIMIT + 1)
    offline = c.continue_readers(a)
    assert len(offline.rows) == 12 and not calls
    c.continue_readers(a, online=True, limit=2)
    assert len(calls) == 2
    complete = c.continue_readers(a, online=True, limit=10)
    assert len(calls) == 8 and len(set(calls)) == 8
    assert all(v["status"] == "ok" for v in complete.rows.values())
    c.continue_readers(a, online=True, limit=10)
    assert len(calls) == 8 and a.file.read_bytes() == before


def test_reader_redirect_cannot_change_edition(tmp_path):
    a = c.Archive(tmp_path)
    row = a.add(GB + "/chigb/hy4/hy4-009.htm", "zh-Hans", "chapter")
    row["reader"] = "IV"
    web = c.Web(tmp_path)
    web.get = Mock(side_effect=[(404, "", b""), (302, GB + "/chigb/hy3_009.htm", b"")])
    with pytest.raises(c.Denied):
        web.fetch(row)
    assert web.get.call_count == 2
