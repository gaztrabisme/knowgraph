"""Invented sample texts for recovery boundary and evidence tests."""

import pytest
from knowgraph import edition_recovery as r

URL = "https://vn.minghui.org/test"
TITLE = "Bên hồ"
TEXT = "Đàn vịt bơi ngang qua hồ vào buổi sớm, trời trong và mặt nước phẳng lặng."


def document():
    head = [
        "---",
        f'title: "{TITLE}"',
        f'source_url: "{URL}"',
        "language: vi",
        "category: jingwen",
        "crawled_at: 2026-05-04",
        "---",
    ]
    body = [
        "## " + TITLE,
        "1",
        "2",
        "3",
        "4",
        "5",
        TITLE,
        TEXT,
        "Sư phụ",
        "4 tháng 5 năm 2026",
        "• " * 9,
        "Bản dịch",
        URL,
    ]
    return "\n".join(head + body).encode()


def test_publication_and_footer():
    body, proof = r.writing(document(), TITLE, URL, "2026")
    assert body.splitlines() == [TITLE, TEXT, "Sư phụ", "4 tháng 5 năm 2026"]
    assert proof["first_nonblank"] == 7 and proof["last_nonblank"] == 10
    assert proof["boundaries"] == "signed"


@pytest.mark.parametrize(
    "key,value",
    [
        ("language: vi", "language: en"),
        ("Sư phụ", "nhà"),
        ("• " * 9, "footer"),
        ("2026-05-04", "2025-05-04"),
        ("Bản dịch", "no marker"),
        ("năm 2026", "năm 1998"),
        ("title:", "other:"),
        (TEXT, "short"),
        (TEXT, TEXT + "龍"),
    ],
)
def test_stale_or_unsafe_article(key, value):
    with pytest.raises(ValueError):
        r.writing(document().replace(key.encode(), value.encode()), TITLE, URL, "2026")


@pytest.mark.parametrize(
    "mistake",
    [
        "http://vn.minghui.org/article",
        "https://vn.minghui.org@invalid.test/",
        "https://vn.minghui.org.example.com/",
        URL + "?download",
        "file:///article",
    ],
)
def test_untrusted_origin(mistake):
    with pytest.raises(ValueError):
        r.trusted(mistake)


def test_gloss_only():
    data = (
        document()
        .decode()
        .replace("\n5\n", "\n龍\nBản nghĩa:\n")
        .replace("• " * 9, "Bản dịch thơ:\nNội dung khác\n" + "• " * 9)
    )
    body, proof = r.writing(data.encode(), TITLE, URL, "2026")
    assert "龍" not in body and "Nội dung khác" not in body
    assert proof["boundaries"] == "meaning"


def test_alternative_poem():
    pages = [
        ["Phiên âm:", TITLE, "Bản nghĩa:", "Buổi sáng", TEXT],
        ["3", TEXT, TEXT, TEXT, "24 tháng 5 năm 2015", "Other"],
    ]
    ev = dict(page=1, date_page=2)
    body, proof = r.poem(pages, TITLE, ev, "2015-05-24")
    assert "Other" not in body and body.startswith("Buổi sáng")
    assert proof["pages"] == [1, 2]
    for title, date in [(TITLE, "2015-05-03"), ("Vườn", "2015-05-24")]:
        with pytest.raises(ValueError):
            r.poem(pages, title, ev, date)


def test_linked_pdf():
    lines = [[TITLE, TEXT], [TEXT, "Lý Hồng Chí", "24 tháng Năm 2015"]]
    body, proof = r.article(lines, TITLE)
    assert proof["pages"] == [1, 2] and body.count(TEXT) == 2
    lines[-1][-1] = "24 tháng Tám 2015"
    with pytest.raises(ValueError):
        r.article(lines, TITLE)


def test_hash_and_paths(tmp_path):
    path = tmp_path / "text"
    path.write_bytes(document())
    digest = r.digest(document())
    assert r.checked(path, digest) == document()
    link = tmp_path / "alias"
    link.symlink_to(path)
    with pytest.raises(ValueError):
        r.checked(link, digest)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        r.checked(path, digest)


def test_recovery_replay(tmp_path, monkeypatch):
    row = dict(
        status="available",
        work_id="pond",
        edition="2026",
        lang="vi",
        url=URL,
        source_path="test.txt",
        source_sha256=r.digest((TEXT * 2).encode()),
        provenance="may_markdown",
        chapter_id="start",
    )
    folder = tmp_path / "sentences/recovery"
    folder.mkdir(mode=0o700, parents=True)
    (folder / "test.txt").write_text(TEXT * 2)
    encoded = r._json([row]).encode()
    (folder / "editions.json").write_bytes(encoded)
    monkeypatch.setattr(r, "DIGEST", r.digest(encoded))
    assert next(r.iter_editions(home=tmp_path))["text"] == TEXT * 2
    (folder / "test.txt").write_text(TEXT)
    with pytest.raises(ValueError):
        list(r.iter_editions(home=tmp_path))
    (folder / "editions.json").write_bytes(b"[]")
    with pytest.raises(ValueError):
        list(r.iter_editions(home=tmp_path))
