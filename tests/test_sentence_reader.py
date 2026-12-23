"""Synthetic sentence library, clipped evidence, separate publications."""

from copy import deepcopy
import json
from hashlib import sha256

import pytest

from knowgraph import sentence_reader as r


def source(i, work, lang, text, *, start=0, recovered=False):
    return dict(
        unit_id="s-" + sha256(str(i).encode()).hexdigest()[:24],
        work_id=work,
        lang=lang,
        chapter_id="Sớm mai",
        source_sha256="e" * 64,
        edition="Mùa xuân 2026",
        start_offset=start,
        end_offset=start + len(text),
        text=text,
        kind="prose",
        recovered=recovered,
        provenance="anthology_alternative" if recovered else None,
        url="https://vn.minghui.org/test.pdf" if recovered else None,
    )


def empty(source, small=False):
    return {
        code: dict(
            status="withheld" if small else "uncertain",
            reason="small_clip" if small else "weak_evidence",
            cross_work=False,
            certified=False,
            targets=[],
            evidence=[],
        )
        for code in r.LANGS
        if code != source["lang"]
    }


def fixture():
    vi = source(1, "garden", "vi", "Hương hoa ngập tràn khu vườn. 🌿")
    en = source(2, "garden", "en", "The garden is fragrant with flowers.")
    zh = source(3, "garden", "zh-Hans", "花园里满是花香。")
    other = source(4, "lake", "vi", "Nụ hoa bên hồ vừa hé mở.", recovered=True)
    next_en = source(
        5, "garden", "en", "Buds open beside the lake.", start=en["end_offset"] + 1
    )
    units = [dict(source=s, slots=empty(s)) for s in (vi, en, next_en, zh, other)]

    def pair(a, b):
        x, y = units[a]["source"], units[b]["source"]
        cross = x["work_id"] != y["work_id"]
        units[a]["slots"][y["lang"]].update(
            status="partial" if cross else "proposed",
            reason="cross_work_overlap" if cross else "direct_anchor",
            cross_work=cross,
            targets=[deepcopy(y)],
            evidence=[
                dict(
                    unit_id=x["unit_id"],
                    target_id=y["unit_id"],
                    comparison=dict(
                        standalone_id="lake",
                        chapter_id="Sớm mai",
                        lang="en",
                        work_id="garden",
                        event_date="2026-05-04",
                    ),
                )
            ],
        )

    for a, b in [(0, 1), (1, 3), (2, 4)]:
        pair(a, b)
        pair(b, a)
    passages = []
    for i, row in enumerate(units):
        u = row["source"]
        item = dict(**row, clip_start=u["start_offset"], clip_end=u["end_offset"])
        s = {
            **u,
            "eligible": True,
            "passage_id": u["unit_id"] if u["recovered"] else f"p{i}",
            "title": "Sương sớm",
        }
        passages.append(dict(source=s, units=[item]))
    passages.insert(
        2,
        dict(
            source={
                **en,
                "eligible": True,
                "passage_id": "clip",
                "start_offset": 1,
                "end_offset": 7,
                "text": en["text"][1:7],
            },
            units=[dict(source=en, clip_start=1, clip_end=7, slots=empty(en, True))],
        ),
    )
    passages.insert(
        3,
        dict(
            source=dict(
                eligible=False, text=None, passage_id="NO-HIDDEN-ID", work_id="garden"
            ),
            units=[],
        ),
    )
    titles = dict(
        garden={
            "vi": "Vườn hoa tháng ba",
            "en": "A March garden",
            "zh-Hans": "三月的花园",
        },
        lake={"vi": "Bên hồ"},
    )
    extra = dict(
        work_id="garden",
        text="Trích đoạn mẫu.",
        source_sha256="a" * 64,
        start_offset=0,
        end_offset=15,
        may_sha256="b" * 64,
        may_start_offset=2,
        may_end_offset=17,
        url="https://vi.falundafa.org/book/example",
    )
    return units, passages, titles, dict(lake=other), extra


def data(path):
    html = path.read_text()
    assert "connect-src 'none'" in html and "NO-HIDDEN-ID" not in html
    return json.loads(html.split('id="data">')[1].split("</script>")[0])


def test_library(tmp_path):
    args = fixture()
    stats = r.build(tmp_path, *args)
    assert (
        stats["works"] == 2
        and stats["units"] == 5
        and stats["small_clips"] == 1
        and stats["script_held"] == 1
    )
    assert stats["cross_links"] == 2 and stats["passages"] == 6
    root = tmp_path / "sentences"
    index = data(root / "index.html")
    for p in root.rglob("*"):
        assert not p.stat().st_mode & 0o077
    page = root / index["prefix"] / r.url_for("garden")
    book = data(page)
    assert len(book["passages"]) == 5
    assert book["rescue"] == args[4]
    assert book["external"][0]["file"] == r.url_for("lake")
    assert book["external"][0]["text"] == args[3]["lake"]["text"]
    assert len(index["books"][0]["keys"]) == 4 * 24
    assert r.build(tmp_path, *args) == stats
    page.write_text("changed")
    with pytest.raises(ValueError):
        r.build(tmp_path, *args)


def test_untrusted_title(tmp_path):
    args = fixture()
    attack = "</script><script>alert(1)</script>"
    args[2]["garden"]["vi"] = attack
    r.build(tmp_path, *args)
    index = tmp_path / "sentences/index.html"
    assert attack not in index.read_text()
    assert data(index)["books"][0]["title"] == attack


@pytest.mark.parametrize(
    "fault",
    [
        "cross",
        "stale",
        "near",
        "clip",
        "certified",
        "hidden",
        "unknown",
        "provenance",
        "script",
    ],
)
def test_inconsistent(tmp_path, fault):
    units, passages, titles, editions, extra = fixture()
    slot = units[0]["slots"]["en"]
    if fault == "cross":
        slot["cross_work"] = True
    if fault == "stale":
        slot["targets"][0]["source_sha256"] = "c" * 64
    if fault == "near":
        slot.update(status="uncertain", reason="weak_evidence")
    if fault == "clip":
        passages[2]["units"][0]["clip_start"] = 3
    if fault == "certified":
        slot["certified"] = True
    if fault == "hidden":
        passages[3]["source"]["text"] = "forbidden"
    if fault == "unknown":
        slot["targets"][0]["unit_id"] = "absent"
    if fault == "provenance":
        units[-1]["source"]["url"] = "https://elsewhere.invalid/"
    if fault == "script":
        units[0]["source"]["text"] = "龍" * len(units[0]["source"]["text"])
    with pytest.raises(ValueError):
        r.build(tmp_path, units, passages, titles, editions, extra)


def test_unsafe_path(tmp_path):
    (tmp_path / "sentences").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        r.build(tmp_path, *fixture())


def test_cross_publication_needs_corroboration(tmp_path):
    args = fixture()
    comparison = args[0][2]["slots"]["vi"]["evidence"][0]["comparison"]
    comparison["chapter_id"] = "different"
    with pytest.raises(ValueError):
        r.build(tmp_path, *args)


def test_cli_requires_guarded_projection(tmp_path, monkeypatch):
    from knowgraph import sentence_align

    folder = tmp_path / "sentences/recovery"
    folder.mkdir(parents=True, mode=0o700)
    payload = b'{"rescue":null}'
    (folder / "inventory.json").write_bytes(payload)
    monkeypatch.setattr(r, "INVENTORY", sha256(payload).hexdigest())
    (folder / "editions.json").write_text("[]")
    monkeypatch.setattr(r.recovery, "DIGEST", sha256(b"[]").hexdigest())
    monkeypatch.setattr(r.sys, "argv", ["sentence_reader"])
    monkeypatch.setattr(r.os, "umask", lambda x: None)
    monkeypatch.setattr(r.sys, "addaudithook", lambda f: None)
    monkeypatch.setattr(r, "home_dir", lambda: tmp_path)
    calls = []

    def rejected(*, home, release):
        calls.append((home, release))
        raise ValueError("guarded")

    monkeypatch.setattr(sentence_align, "iter_units", rejected)
    with pytest.raises(SystemExit, match="verify"):
        r.main()
    assert (
        calls == [(tmp_path, True)] and not (tmp_path / "sentences/index.html").exists()
    )


def test_read_only_pilot():
    attack = "</script><script>alert(1)</script>"
    deck = dict(cards=[])
    destinations = {}
    for i in range(15):
        card = dict(query="Vườn hoa " + str(i) + attack, passages=[])
        for j in range(4):
            token = str(4 * i + j)
            card["passages"].append(
                dict(
                    id=token,
                    work_id="garden",
                    text="Vườn hoa bên hồ. " * 10,
                    lang="vi",
                    basis="native",
                    grade=3,
                    judge="hidden-model",
                )
            )
            destinations[token] = (r.url_for("garden"), "p #" + token)
        deck["cards"].append(card)
    html = r.companion(deck, destinations, "b" * 64)
    assert attack not in html and "hidden-model" not in html and "grade" not in html
    assert "connect-src 'none'" in html and "noopener noreferrer" in html
    payload = json.loads(html.split('id="data">')[1].split("</script>")[0])
    assert len(payload["cards"]) == 15 and payload["cards"][0]["query"].endswith(attack)
    items = [p for c in payload["cards"] for p in c["items"]]
    assert [p["number"] for p in items] == list(range(1, 5)) * 15 and len(items) == 60
    assert all(
        p["preview"].endswith("…")
        and len(p["preview"]) <= 95
        and p["href"].endswith("#p%20%23" + str(i))
        for i, p in enumerate(items)
    )
    destinations["0"] = (r.url_for("different"), "p #0")
    with pytest.raises(ValueError):
        r.companion(deck, destinations, "b" * 64)
