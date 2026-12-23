"""Synthetic source material only."""

from copy import deepcopy
import json
import pytest
from knowgraph import calibration_review_en_vi as page


def sample():
    manifest = dict(
        blind_sha256="a" * 64,
        snapshot_sha256="b" * 64,
        quarantine_sha256="c" * 64,
        rubric_sha256="d" * 64,
    )
    identity = page._digest(list(manifest.values()))
    data, context = {}, {}
    for i in range(12):
        k = f"{i:016x}"
        data[k] = []
        context[k] = {}
        for side, lang in (("a", "vi"), ("b", "en")):
            vi = lang == "vi"
            title = "Một buổi sáng bên sông" if vi else "A Morning by the River"
            before = (
                "Mặt trời bắt đầu ló sau rặng tre. Một làn sương mỏng vẫn còn phủ trên mặt nước."
                if vi
                else "The sun was rising behind the bamboo. A fine mist still hung low over the water."
            )
            after = (
                "Qua bên kia sông, chúng tôi dừng lại bên một gốc cây và nhìn con thuyền quay về."
                if vi
                else "On the far bank, we stopped in the shade of a tree and watched the boat turn back."
            )
            text = (
                "Khi thuyền cập bến, bà cất chiếc ô màu xanh vào giỏ, rồi chậm rãi bước xuống con đường nhỏ dẫn ra chợ."
                if vi
                else "When the boat reached the bank, she put her blue umbrella in her basket and stepped slowly onto the narrow path to the market."
            )
            pre = "" if i == 0 else "☀️ "
            post = "" if i == 0 else " …"
            fs = len(before) + 2
            a = fs + len(pre)
            b = a + len(text)
            z = b + len(post) + 2
            src = dict(
                text=text,
                unit_id="s-" + k + "-" + lang,
                lang=lang,
                work_id="morning",
                edition="2025",
                chapter_id="river",
                source_sha256="a" * 64,
                start_offset=a,
                end_offset=b,
                url=None,
                provenance=None,
                kind="prose",
                recovered=False,
            )
            data[k].append(src)
            title2 = title if i == 0 else ("Bến đò" if vi else "The Crossing")
            context[k][side] = dict(
                **src,
                title=title,
                section=title2,
                section_basis="standalone" if i == 0 else "chapter",
                before=dict(
                    text=before, start_offset=0, end_offset=len(before), kind="prose"
                ),
                focus=dict(
                    text=pre + text + post,
                    start_offset=fs,
                    end_offset=z - 2,
                    kind="prose",
                ),
                after=dict(
                    text=after, start_offset=z, end_offset=z + len(after), kind="prose"
                ),
                clip_start=len(pre),
                clip_end=len(pre) + len(text),
                votes={"secret": "unseen"},
                archive_sha256="d" * 64,
                archive_route="test",
                index_url="https://en.falundafa.org/",
                paragraph_basis="publisher_html",
                omitted_note_markers=0,
            )
            context[k][side]["url"] = "https://en.falundafa.org/"
    identity_keys = {k: page._digest([identity, "human", k])[:16] for k in data}
    order = sorted(
        identity_keys, key=lambda k: page._digest(["reading order", identity_keys[k]])
    )
    old = dict(
        priority=[identity_keys[k] for k in order[:2]],
        items=[dict(id=identity_keys[k], reader=True) for k in order],
    )
    report = {"summary": {"triage": {"held": order[:1], "blind_spots": order[1:2]}}}
    return manifest, data, context, report, old


def fixture():
    d = page.deck_for(*sample())
    # Illustrate a standalone title first in the synthetic browser check.
    d["priority"][0] = next(
        i["id"] for i in d["items"] if i["sides"][0]["section_basis"] == "standalone"
    )
    if d["priority"][1] == d["priority"][0]:
        d["priority"][1] = next(
            i["id"] for i in d["items"] if i["id"] != d["priority"][0]
        )
    return d


def test_context_visibility_order_and_payload():
    items = sample()
    d = page.deck_for(*items)
    assert d["priority"] == items[-1]["priority"]
    assert [r["id"] for r in d["items"]] == [r["id"] for r in items[-1]["items"]]
    assert all([s["lang"] for s in r["sides"]] == ["en", "vi"] for r in d["items"])
    txt = page.render(d)
    for forbidden in (
        "unseen",
        "votes",
        "zh-Hans",
        "fetch(",
        "innerHTML",
        "localStorage",
        "%%",
    ):
        assert forbidden not in txt
    assert "connect-src 'none'" in txt
    first = next(iter(items[2].values()))["a"]
    first["title"] = "</script><script>danger()</script>"
    changed = page.deck_for(*items)
    assert d["version"] != changed["version"]
    assert first["title"] not in page.render(changed)


def test_stale_clip_order_or_script_blocks_build():
    for change in (
        {"clip_start": 1},
        {"clip_end": False},
        {"title": "错误"},
        {"source_sha256": "old"},
        {"lang": "zh-Hans"},
        {"section_basis": "inferred"},
        {"before": dict(text="x", start_offset=200, end_offset=201, kind="prose")},
    ):
        items = sample()
        next(iter(items[2].values()))["b"].update(change)
        with pytest.raises(ValueError):
            page.deck_for(*items)
    items = sample()
    items[-1]["priority"].reverse()
    with pytest.raises(ValueError):
        page.deck_for(*items)


def test_new_ratings_only():
    d = fixture()
    x = dict(
        schema=page.SCHEMA,
        version=d["version"],
        answers=[dict(id=k, value=v) for k, v in zip(d["priority"], ("P", "later"))],
    )
    assert page.validate(x, d) == dict(checked=2, reviewed=1, skipped=1)
    for change in (
        dict(schema="knowgraph.reading-check.v1"),
        dict(version="old"),
        dict(answers=x["answers"] * 2),
        dict(approved=True),
    ):
        with pytest.raises(ValueError):
            page.validate({**x, **change}, d)
    for change in (
        dict(value="meaning"),
        dict(value=None),
        dict(id="bad"),
        dict(role="reader"),
    ):
        y = deepcopy(x)
        y["answers"][0].update(change)
        with pytest.raises(ValueError):
            page.validate(y, d)


def test_retains_legacy_bytes_and_rejects_unexpected_destination(tmp_path, monkeypatch):
    root = page.pages.private(tmp_path / "calibration")
    legacy = '<script id="data">{}</script>'
    initial = root / "review-vi.html"
    page.pages._publish(initial, legacy)
    monkeypatch.setattr(page, "OLD_SHA", page.evidence.digest(legacy.encode()))
    d = fixture()
    monkeypatch.setattr(page, "packet", lambda *args: d)
    out = page.run(tmp_path)
    assert out == page.run(tmp_path)
    assert (root / page.LEGACY).read_text() == legacy
    assert initial.read_bytes() == (root / "review-en-vi.html").read_bytes()
    assert all(not p.stat().st_mode & 0o077 for p in root.iterdir())
    answers = tmp_path / "d.json"
    answers.write_text(
        json.dumps(dict(schema=page.SCHEMA, version=d["version"], answers=[]))
    )
    assert page.run(tmp_path, answers) == dict(checked=0)
    initial.write_text("different")
    with pytest.raises(ValueError):
        page.run(tmp_path)
    assert initial.read_text() == "different"
