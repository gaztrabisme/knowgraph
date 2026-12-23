from copy import deepcopy
from hashlib import sha256
import json

import pytest

from knowgraph import pilot_review as ui
from knowgraph.review_sources import assemble


def fixture():
    aid = dict(schema=ui.SCHEMA, deck="1" * 64, vietnamese_sha256="2" * 64, cards=[])
    origins, checked, context = {}, {}, {}
    for i in range(15):
        card = dict(
            query="Chi tiết nào cho thấy cảnh vật bên hồ đang đổi mùa?", passages=[]
        )
        if i % 3 != 2:
            card["original_query"] = "How does the lakeside change with the season?"
        for j in range(4):
            index = 4 * i + j
            key = f"p{i}_{j}"
            pid = sha256(key.encode()).hexdigest()[:24]
            lang = "vi" if index >= 40 else ("en" if index % 2 == 0 else "zh-Hans")
            native = lang == "vi"
            original = {
                "en": "New buds appear by the lake.",
                "vi": "Những mầm non xuất hiện bên hồ.",
                "zh-Hans": "湖边的小树长出了嫩芽。",
            }[lang]
            base = dict(
                lang=lang, work_id="nhat-ky", edition="2020", chapter_id="Mùa xuân"
            )
            origins[pid] = dict(
                **base,
                text=original,
                source_sha256="a" * 64,
                start_offset=13,
                end_offset=13 + len(original),
            )
            entry = dict(
                id=pid,
                **base,
                text=original if native else "Bên bờ hồ, những chồi non vừa nhú.",
            )
            if not native:
                entry["original_text"] = original
            card["passages"].append(entry)
            if j == 3 and not native:
                continue
            variant = j == 1 and not native
            nearby = j == 2 and not native
            text = (
                original
                if native
                else (
                    "Trời vừa hửng sáng, sương vẫn chưa tan."
                    if nearby
                    else "Cây ven hồ hé những chồi non. Trên mặt nước phẳng lặng, vài vệt nắng đầu ngày hắt lên những cánh hoa rơi."
                )
            )
            target = context if nearby else checked
            target[key] = dict(
                text=text,
                lang="vi",
                work_id="nhat-ky-khac" if variant else base["work_id"],
                edition="2020",
                chapter_id="Mùa xuân",
                source_sha256="a" * 64 if native else "e" * 64,
                original_sha256="a" * 64,
                start_offset=13,
                end_offset=13 + len(text),
                original_start_offset=13,
                original_end_offset=13 + len(original),
                reviewed="original"
                if native
                else "context"
                if nearby
                else "model_match",
                proxy_recorded=True,
                provenance="official_url_registry"
                if variant
                else "official_archive_exact",
                archive_sha256="b" * 64,
                decision="partial" if nearby else "same",
                relation="related_work" if variant else "same_work",
                url="https://vi.falundafa.org/synthetic.html",
                before="forbidden-neighbor",
                grade=3,
                confidence="forbidden-confidence",
            )
        aid["cards"].append(card)
    return aid, origins, checked, context


def test_verified_display_modes():
    inputs = fixture()
    previous = deepcopy(inputs)
    page = assemble(*inputs)
    assert previous == inputs
    assert page == assemble(*inputs)
    a, b, c, d = page["cards"][0]["passages"]
    assert a["basis"] == "matched" and a["text"] == inputs[2]["p0_0"]["text"]
    assert b["basis"] == "variant" and b["locator"]["work_id"] == "nhat-ky-khac"
    assert (
        c["basis"] == "machine"
        and c["text"] == inputs[0]["cards"][0]["passages"][2]["text"]
    )
    assert c["context"]["text"] == inputs[3]["p0_2"]["text"]
    assert d["basis"] == "machine" and "context" not in d
    assert all(
        r["basis"] == "native" for card in page["cards"][-5:] for r in card["passages"]
    )
    for i, card in enumerate(page["cards"]):
        original = inputs[0]["cards"][i]
        assert card["query"] == original["query"]
        for p, q in zip(card["passages"], original["passages"], strict=True):
            assert (
                p.get("original_text") == q.get("original_text") and p["id"] == q["id"]
            )
    content = ui.render(page)
    assert "forbidden-" not in content and "connect-src 'none'" in content
    assert "calibration-vi-sources-" in content and "<!--" not in content
    assert "Xem thêm đoạn cùng tác phẩm" in content
    assert "grade" not in json.dumps(page)


@pytest.mark.parametrize(
    "key,field,value",
    [
        ("p0_0", "original_sha256", "f" * 64),
        ("p0_1", "original_start_offset", 23),
        ("p0_0", "reviewed", "partial"),
        ("p0_0", "decision", "partial"),
        ("p0_2", "decision", "same"),
        ("p0_2", "relation", "related_work"),
        ("p0_2", "work_id", "changed"),
        ("p0_2", "reviewed", "model_match"),
        ("p0_0", "lang", "en"),
        ("p0_0", "url", "https://vi.falundafa.org@localhost"),
        ("p0_0", "url", "https://fake.example/"),
        ("p0_0", "url", "javascript:alert(1)"),
        ("p0_0", "provenance", "third_party"),
        ("p0_0", "start_offset", 14),
        ("p0_0", "proxy_recorded", "true"),
        ("p0_1", "relation", "same_work"),
        ("p12_2", "source_sha256", "e" * 64),
        ("p13_1", "reviewed", "model_match"),
    ],
)
def test_reject_mismatch(key, field, value):
    a, b, c, d = fixture()
    (c if key in c else d)[key][field] = value
    with pytest.raises(ValueError):
        assemble(a, b, c, d)


def test_native_and_extra_context_require_verified_identity():
    a, b, c, d = fixture()
    del c["p10_1"]
    with pytest.raises(ValueError):
        assemble(a, b, c, d)
    a, b, c, d = fixture()
    d["p15_1"] = d["p0_2"]
    with pytest.raises(ValueError):
        assemble(a, b, c, d)


def test_digest_and_comparisons():
    a, b, c, d = fixture()
    page = assemble(a, b, c, d)
    c["p0_0"]["text"] = c["p0_0"]["text"][:-1] + "!"
    assert assemble(a, b, c, d)["sources_sha256"] != page["sources_sha256"]
    evidence = {p["id"]: p["basis"] for card in page["cards"] for p in card["passages"]}
    keys = list(evidence)
    evidence[keys[0]] = "original"
    evidence[keys[1]] = "vi"
    evidence[keys[2]] = "machine_context"
    export = dict(
        schema=ui.SCHEMA,
        deck=page["deck"],
        evidence=evidence,
        view="vi-sources",
        vietnamese_sha256=page["vietnamese_sha256"],
        sources_sha256=page["sources_sha256"],
        ratings=[dict(id=k, grade=1, flag=False) for k in keys],
    )
    lookup = {k: k for k in keys}
    models = [{k: dict(grade=2) for k in keys}] * 2
    out = ui.compare(export, page, lookup, models)
    groups = out["comparisons_by_evidence"]
    assert "comparisons" not in out
    assert {k: g["qwen4"]["paired"] for k, g in groups.items()} == dict(
        original=1, vi=1, machine_context=1, matched=9, variant=9, native=20, machine=19
    )
    for bad in (
        {**export, "sources_sha256": "old"},
        {**export, "view": "vi"},
        {**export, "evidence": {**evidence, keys[3]: "machine_context"}},
        {**export, "evidence": {**evidence, keys[4]: "native"}},
        {**export, "evidence": {}},
    ):
        with pytest.raises(ValueError):
            ui.compare(bad, page, lookup, models)


def test_sources_private_cli_and_old_ratings(tmp_path, monkeypatch, capsys):
    from knowgraph import alignment_check, pilot_judge

    folder = tmp_path / "pilot"
    folder.mkdir(mode=0o700)
    aid, origins, checked, context = fixture()
    home = tmp_path
    data = dict(
        spans=[{**p, "passage_id": k} for k, p in origins.items()],
        verified_registry=True,
    )
    lookup = {token: (0, token) for token in origins}
    votes = [{key: dict(grade=2) for key in lookup.values()}] * 2
    old = deepcopy(aid)
    old.pop("vietnamese_sha256")
    vi_page = ui.render(aid)
    ui._write(folder / "review.html", ui.render(old))
    ui._write(folder / "review-vi.html", vi_page)
    ui._write(folder / "version.txt", "a" * 64)
    monkeypatch.setattr(ui, "VI_PAGE_SHA", sha256(vi_page.encode()).hexdigest())
    monkeypatch.setattr(ui, "load_version", lambda path: data)
    monkeypatch.setattr(
        pilot_judge, "load_result", lambda h, v, a: dict(model=pilot_judge.MODELS[a])
    )
    monkeypatch.setattr(
        ui,
        "prepare",
        lambda d, r: (
            old,
            dict(selected=15, selected_pairs=dict(total=60)),
            lookup,
            votes,
            [],
        ),
    )
    monkeypatch.setattr(ui, "vietnamese_view", lambda f, d: aid)
    monkeypatch.setattr(
        alignment_check, "load_snapshot", lambda home: (checked, context, {})
    )
    monkeypatch.setattr(ui, "home_dir", lambda: home)
    monkeypatch.setattr(ui.sys, "argv", ["pilot_review", "--vi-sources"])
    monkeypatch.setattr(ui.sys, "addaudithook", lambda f: None)
    monkeypatch.setattr(ui.os, "umask", lambda m: None)
    legacy = [folder / p for p in ("review.html", "review-vi.html")]
    snapshots = [(p.stat().st_ino, p.read_bytes()) for p in legacy]
    ui.main()
    summary = json.loads(capsys.readouterr().out)
    assert summary == {
        "cases": 15,
        "passages": 60,
        "file": "pilot/review-vi-sources.html",
    }
    target = folder / "review-vi-sources.html"
    assert target.stat().st_mode & 0o777 == 0o600
    assert snapshots == [(p.stat().st_ino, p.read_bytes()) for p in legacy]
    displayed = assemble(aid, origins, checked, context)
    assert target.read_text() == ui.render(displayed)
    path = folder / "votes.json"
    ratings = dict(
        deck=aid["deck"],
        schema=aid["schema"],
        ratings=[dict(id=k, grade=1, flag=False) for k in lookup],
    )
    path.write_text(ui._json(ratings))
    assert ui.run(home, path)["comparisons"]["qwen4"]["paired"] == 60
    ratings.update(
        view="vi", vietnamese_sha256=aid["vietnamese_sha256"], original_ids=[]
    )
    path.write_text(ui._json(ratings))
    assert ui.run(home, path)["comparisons"]["qwen4"]["paired"] == 60
    ratings.pop("original_ids")
    ratings.update(
        view="vi-sources",
        sources_sha256=displayed["sources_sha256"],
        evidence={
            p["id"]: p["basis"] for c in displayed["cards"] for p in c["passages"]
        },
    )
    path.write_text(ui._json(ratings))
    assert (
        ui.run(home, path)["comparisons_by_evidence"]["native"]["qwen4"]["paired"] == 20
    )
    assert len(list(folder.glob("comparison-*.json"))) == 3
    ui._write(folder / "review-vi.html", vi_page + " ")
    with pytest.raises(ValueError):
        ui.run(home, path)
