"""Local fixtures only. The queue never certifies a candidate."""

from datetime import date
import pytest
from scripts import reconcile as r


def make_row(root, url, data, kind="chapter"):
    digest = r.sha(data)
    rel = f"blobs/{digest}.html"
    (root / "blobs").mkdir(exist_ok=True)
    (root / rel).write_bytes(data)
    return dict(
        lang="en",
        url=url,
        format="html",
        status="ok",
        work_id="en1",
        path=rel,
        kind=kind,
        sha256=digest,
        bytes=len(data),
        edition="test",
        text_chars=1500,
    )


def test_standalone_title_and_nearby_full_date():
    pages = [["Heading • two", "candidate"], ["14 tháng 2 năm 2014"]]
    hits = list(r.page_hits(pages, "heading two", date(2014, 2, 14)))
    assert hits == [dict(page=1, heading_line=1, date_page=2)]
    assert not list(r.page_hits(pages, "heading", date(2014, 2, 14)))
    assert not list(r.page_hits(pages, "heading two", date(2014, 2, 15)))
    assert not list(
        r.page_hits([pages[0], [], pages[1]], "heading two", date(2014, 2, 14))
    )
    assert not list(
        r.page_hits(
            [["Heading two"] + ["filler"] * 24 + pages[1]],
            "heading two",
            date(2014, 2, 14),
        )
    )


@pytest.mark.parametrize(
    ("href", "kind", "expected"),
    [
        ("note", "html", "same_page_anchor"),
        ("download.doc", "doc", "alternate_html"),
        ("books.html", "html", "navigation_index"),
        ("absent", "html", "unresolved"),
    ],
)
def test_link_disposition(tmp_path, href, kind, expected):
    parent = make_row(
        tmp_path,
        "https://example.test/sub/chapter.html",
        f'<a href="{href}">*</a><a name="note"></a>'.encode(),
    )
    index = make_row(
        tmp_path, "https://example.test/books.html", b"<html>index</html>", "index"
    )
    failed = dict(
        parent_url=parent["url"],
        url="https://example.test/sub/" + href,
        format=kind,
        work_id=parent["work_id"],
    )
    rows = {x["url"]: x for x in [parent, index]}
    result = r.english(tmp_path, rows, failed)
    assert result["status"] == expected
    assert result["failed_url"] == failed["url"]
    failed["url"] = "https://example.test/not-linked"
    with pytest.raises(ValueError, match="literal"):
        r.english(tmp_path, rows, failed)


def test_rejects_modified_and_linked_source(tmp_path):
    x = make_row(tmp_path, "https://example.test/a", b"source")
    p = tmp_path / x["path"]
    p.write_bytes(b"change")
    with pytest.raises(ValueError, match="hash"):
        r.blob(tmp_path, x)
    p.unlink()
    target = tmp_path / "outside"
    target.write_bytes(b"source")
    p.symlink_to(target)
    with pytest.raises(ValueError, match="Unsafe"):
        r.blob(tmp_path, x)


def test_changed_snapshot_refuses_to_emit(tmp_path):
    (tmp_path / "manifest.jsonl").write_text("{}\n")
    out = tmp_path / "new-output"
    with pytest.raises(ValueError, match="snapshot"):
        r.run(tmp_path, None, None, out)
    assert not out.exists()
