from hashlib import sha256

import numpy as np
import pytest

from knowgraph import alignment as a


def test_contiguous_multiline_unicode_and_clipped_query():
    text = "Trước. bông hoa nhài\n\nNở trong đêm! Sau."
    words, left, right = a.tokenize(text)
    cue = a.tokenize("BÔNG hoa nhài nở trong đêm")[0]
    peaks, weights = a.anchors(cue, words)
    lo, hi, matched, first, last = a.refine(
        cue, words, int(peaks.argmax()) + 3, weights
    )
    start, end = a.boundaries(text, left, right, lo, hi)
    assert text[start:end] == "bông hoa nhài\n\nNở trong đêm!"
    assert (matched, first, last) == (6, 0, 0)
    row = dict(source_sha256=sha256(text.encode()).hexdigest(), chapter_id="a")
    loc = a.evidence({"edition": "v1"}, text, row, start, end)
    assert loc["text"] == text[loc["start_offset"] : loc["end_offset"]]
    assert loc["before"] + loc["text"] + loc["after"] == text


def test_missing_anchor_and_reordered_terms():
    cue = "x y z".split()
    t = "far above light stone".split()
    assert a.refine(cue, t, 2, a.anchors(cue, t)[1]) is None
    reversed_words = list(reversed(cue))
    assert a.refine(cue, reversed_words, 1, a.anchors(cue, reversed_words)[1]) is None


def test_reciprocity_and_monotonic_context():
    pieces = [
        "this is the start here.",
        "a bright yellow star above the lake!",
        "snow covers every rock.",
    ]
    text = "\n".join(pieces)
    rows = [
        dict(
            chapter_id=f"c{i}",
            start_offset=text.index(s),
            end_offset=text.index(s) + len(s),
            source_sha256=sha256(text.encode()).hexdigest(),
        )
        for i, s in enumerate(pieces)
    ]
    sim = np.array([[1, 0.91, 0.1], [0.2, 0.85, 0.1], [0, 0, 0.99]])
    result = a.propose(pieces[1], text, rows, {"edition": "original"}, sim, 1)
    top = result[0]
    assert top["text"] == pieces[1]
    assert top["dense_rank"] == 1 and top["reverse_rank"] == 2
    assert top["neighbor_deltas"] == [-1, 1]
    assert top["certified"] is False
    assert (
        a.propose("unrelated words absent", text, rows, {"edition": "original"}, sim, 1)
        == []
    )


def test_repeated_text_can_be_ambiguous():
    sample = "Four green leaves in the park."
    other = "other words in the middle " * 5
    text = sample + " " + other + sample
    rows = [
        dict(
            chapter_id="ch",
            start_offset=i,
            end_offset=i + len(sample),
            source_sha256="a" * 64,
        )
        for i in (0, len(text) - len(sample))
    ]
    results = a.propose(
        sample, text, rows, dict(edition="ed"), np.asarray([[0.8, 0.8]]), 0
    )
    assert (
        len(results) == 2 and results[0]["margin"] == 0 and not results[0]["certified"]
    )


def test_exact_chapter_alias_required(monkeypatch):
    w, ch, title, alt = "w", "unit", "sample conference", "w-vi"
    monkeypatch.setattr(
        a, "RELATED", {(w, ch): (sha256(title.encode()).hexdigest(), alt)}
    )
    row = dict(work_id=w, chapter_id=ch, passage_id="x")
    reg = {w: {}, alt: {"vi": {"status": "skipped"}}}
    assert a.target(row, {"x": "unrelated"}, reg) == (None, "missing")
    assert a.target(row, {"x": title}, reg) == (alt, "related_work")
    assert a.target(dict(row, chapter_id="bad"), {"x": title}, reg) == (None, "missing")


def test_private_replay_refuses_changes(tmp_path):
    a.write(tmp_path, "test.json", {"x": {"status": "candidate"}})
    path = tmp_path / "test.json"
    assert path.stat().st_mode & 0o777 == 0o400
    assert a.pinned(path, sha256(path.read_bytes()).hexdigest()) == path.read_bytes()
    with pytest.raises(ValueError):
        a.pinned(path, "a" * 64)
    with pytest.raises(ValueError):
        a.write(tmp_path, "test.json", {"x": {"status": "uncertain"}})
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(ValueError):
        a.pinned(link, sha256(path.read_bytes()).hexdigest())


def test_script_and_range_checks():
    doc = "silk 臺灣"
    meta = dict(edition="v1")
    row = dict(source_sha256=sha256(doc.encode()).hexdigest(), chapter_id="test")
    for x, y in ((0, len(doc)), (-1, 3), (1, 1), (0, 20)):
        with pytest.raises(ValueError):
            a.evidence(meta, doc, row, x, y)


def test_edge_windows_do_not_invent_text():
    words = " ".join(f"word{i}" for i in range(75))
    entry = dict(before="", text=words, after="")
    for end in (False, True):
        refs, opts = a.edge_options(words, words, entry, end)
        assert 0 in opts and len(refs) == 2
        assert all(s in words and s for s, _ in opts.values())
        assert a.edge_options(words, "a", entry, end) == ([], {})


def test_archive_authority_requires_exact_metadata_and_verified_download(
    tmp_path, monkeypatch
):
    work = tmp_path / "work"
    cache = work / "cache/downloads"
    cache.mkdir(parents=True)
    file = cache / "example.html"
    file.write_bytes(b"sample")
    monkeypatch.setattr(a, "ARCHIVE", work)
    url = "https://vi.falundafa.org/example"
    record = dict(status="included", edition="edition", manifest_output_id="e")
    reg = {"sample": {"vi": record}}
    entry = dict(id="e", language="vi", source_url=url, source_item_id="s")
    source = dict(
        status="cached",
        url=url,
        path="work/cache/downloads/example.html",
        sha256=sha256(file.read_bytes()).hexdigest(),
        final_url="https://r.jina.ai/https://vi.falundafa.org/example",
    )
    staged = dict(language="vi", chosen_source=url, sources=[source])

    def resolve():
        return a.source_info(reg, {"e": entry}, {"s": staged}, "sample", "vi")

    info = resolve()
    assert (
        info["via_proxy"]
        and info["url"] == url
        and info["archive_sha256"] == source["sha256"]
    )
    for obj, k, v in [
        (record, "status", "skipped"),
        (entry, "language", "gb"),
        (staged, "chosen_source", "https://example.invalid"),
        (source, "sha256", "0" * 64),
    ]:
        with monkeypatch.context() as change:
            change.setitem(obj, k, v)
            with pytest.raises(ValueError):
                resolve()
    for malformed in (
        "https://vi.falundafa.org@localhost/test",
        "http://vi.falundafa.org",
        "https://vi.falundafa.org:9999",
    ):
        with monkeypatch.context() as change:
            change.setitem(staged, "chosen_source", malformed)
            change.setitem(entry, "source_url", malformed)
            change.setitem(source, "url", malformed)
            with pytest.raises(ValueError):
                resolve()
