import json
from copy import deepcopy
from pathlib import Path

import pytest

from knowgraph import pilot_review as ui


def sample():
    data = {"version": "c" * 64, "cases": [], "spans": [], "judgments": []}
    results = {
        a: dict(alias=a, version=data["version"], results=[]) for a in ui.ALIASES
    }
    for i in range(50):
        ids = [f"secret-passage-{i}-{j}" for j in range(4)]
        cid = f"private-case-{i}"
        data["cases"].append(
            dict(
                id=cid,
                query="Những chi tiết nào miêu tả sự chuyển mùa bên hồ?",
                candidate_ids=ids,
                slice=ui.SLICES[i % 9],
                approved=False,
                split="diagnostic",
            )
        )
        for pid in ids:
            data["spans"].append(
                dict(
                    passage_id=pid,
                    text="Tháng ba, những chiếc lá mới bắt đầu mở ra bên bờ hồ. Trên mặt nước, ánh nắng đầu ngày phản chiếu những vệt xanh nhạt. Một chiếc thuyền nhỏ trôi qua vành lau. Gió vẫn lạnh, nhưng trên những cành khô đã có nụ.",
                    work_id="notes",
                    chapter_id="Spring",
                    edition="Notebook",
                    lang="vi",
                )
            )
        for alias, model in results.items():
            ratings = [
                dict(
                    passage_id=p,
                    case_id=cid,
                    wording=True,
                    translation=False,
                    authority=True,
                    unanswerable=False,
                    grade=0 if alias == "nemo" and i % 2 else j,
                )
                for j, p in enumerate(ids)
            ]
            model["results"].append(
                dict(case_id=cid, status="ok", ratings=ratings, unanswerable=False)
            )
    return data, results


def exported(deck, lookup):
    return dict(
        schema=ui.SCHEMA,
        deck=deck["deck"],
        ratings=[dict(id=t, grade=1, flag=False) for t in lookup],
    )


def test_stratified_blind():
    d, r = sample()
    deck, summary, lookup, _, issues = ui.prepare(d, r)
    assert len(deck["cards"]) == 15 and len(lookup) == 60
    assert set(summary["distribution"]) == set(ui.SLICES)
    assert set(summary["distribution"].values()) == {1, 2}
    assert summary["consensus"] == 7 and len(issues) == 75
    for secret in (
        "nemo",
        "qwen4",
        "secret-passage",
        "private-case",
        "translation",
        "wording",
        "consensus",
        "authority",
        "diagnostic",
    ):
        assert secret not in json.dumps(deck)
    assert ui.prepare(d, r)[0] == deck


def test_partial_models_are_withheld():
    d, r = sample()
    for status, item in zip(("invalid", "abstain"), r["nemo"]["results"]):
        item.update(status=status, ratings=[], unanswerable=None)
    _, summary, _, _, _ = ui.prepare(d, r)
    assert summary["all"]["missing"] == 8
    assert summary["all"]["paired"] == 192
    assert summary["triage"]["missing"] == 8
    r["nemo"]["results"].pop()
    with pytest.raises(ValueError):
        ui.prepare(d, r)


def test_invalid_input():
    d, r = sample()
    d["cases"][0]["approved"] = True
    with pytest.raises(ValueError):
        ui.prepare(d, r)
    d["cases"][0]["approved"] = False
    r["nemo"]["results"][0]["ratings"][1]["grade"] = True
    with pytest.raises(ValueError):
        ui.prepare(d, r)


def test_ordinal_agreement():
    assert ui.agreement([(0, 0), (3, 3)])["weighted_kappa"] == 1
    assert ui.agreement([(0, 3), (3, 0)])["weighted_kappa"] == -1
    assert ui.agreement([(1, 1)] * 3)["weighted_kappa"] is None
    assert ui.agreement([(None, 0)])["exact"] is None
    result = ui.agreement([(0, 0), (1, 2), (2, 1), (3, 3), (None, 0)])
    assert result["exact"] == 0.5 and result["binary"] == 0.5
    assert result["weighted_kappa"] == pytest.approx(0.6)
    assert result["missing"] == 1


def test_human_grades_exclude_flags_and_unsure():
    deck, _, lookup, votes, _ = ui.prepare(*sample())
    e = exported(deck, lookup)
    e["ratings"][0]["grade"] = None
    e["ratings"][1]["flag"] = True
    frozen = deepcopy(e)
    out = ui.compare(e, deck, lookup, votes)
    assert e == frozen and out["rated"] == 58 and out["flagged"] == out["unsure"] == 1
    assert all(m["paired"] == 58 for m in out["comparisons"].values())


@pytest.mark.parametrize("bad", [-1, 4, 1.5, True, False, "3", {}])
def test_bad_grade(bad):
    deck, _, lookup, votes, _ = ui.prepare(*sample())
    e = exported(deck, lookup)
    e["ratings"][0]["grade"] = bad
    with pytest.raises(ValueError):
        ui.compare(e, deck, lookup, votes)


def test_mismatched_exports():
    deck, _, lookup, votes, _ = ui.prepare(*sample())
    for mutate in (
        lambda e: e["ratings"].pop(),
        lambda e: e.update(deck="changed"),
        lambda e: e["ratings"].append(e["ratings"][0]),
        lambda e: e.update(approved=True),
        lambda e: e["ratings"][0].update(id="foreign"),
        lambda e: e["ratings"][0].update(flag="false"),
    ):
        e = exported(deck, lookup)
        mutate(e)
        with pytest.raises(ValueError):
            ui.compare(e, deck, lookup, votes)


def test_hostile_content_inert(tmp_path):
    deck = ui.prepare(*sample())[0]
    attack = '</script><img src="https://example.invalid"><script>throw Error();'
    deck["cards"][0]["passages"][0]["text"] = attack
    html = ui.render(deck)
    assert attack not in html
    assert "connect-src 'none'" in html and "default-src 'none'" in html
    assert "innerHTML" not in html and "localStorage" not in html and "%%" not in html
    assert json.loads(html.split('id="data">')[1].split("</script>")[0]) == deck
    path = tmp_path / "review.html"
    ui._write(path, html)
    assert path.stat().st_mode & 0o777 == 0o600
    symlink = Path(tmp_path / "other.html")
    symlink.symlink_to(path)
    with pytest.raises(ValueError):
        ui._write(symlink, "changed")
    assert path.read_text() == html


def test_cli_end_to_end(tmp_path, monkeypatch):
    from knowgraph import pilot_judge

    d, r = sample()
    d["verified_registry"] = True
    for alias, v in r.items():
        v["model"] = pilot_judge.MODELS[alias]
    frozen = deepcopy(d)
    folder = tmp_path / "pilot"
    folder.mkdir(mode=0o700)
    (folder / "version.txt").write_text(d["version"])
    monkeypatch.setattr(ui, "load_version", lambda path: d)
    monkeypatch.setattr(
        pilot_judge, "load_result", lambda home, version, alias: r[alias]
    )
    totals = ui.run(tmp_path)
    assert totals["selected"] == 15 and (folder / "review.html").is_file()
    deck, _, lookup, _, _ = ui.prepare(d, r)
    path = tmp_path / "votes.json"
    path.write_text(json.dumps(exported(deck, lookup)))
    assert ui.run(tmp_path, path)["rated"] == 60
    assert len(list(folder.glob("comparison-*.json"))) == 1 and frozen == d
    path.write_text('{"ratings":[],"ratings":[]}')
    with pytest.raises(ValueError):
        ui.run(tmp_path, path)
    r["nemo"]["model"] = "unexpected"
    with pytest.raises(ValueError):
        ui.run(tmp_path)


def test_launch_hides_grade_distributions(monkeypatch, capsys):
    monkeypatch.setattr(ui.sys, "argv", ["pilot_review"])
    monkeypatch.setattr(ui.sys, "addaudithook", lambda f: None)
    monkeypatch.setattr(ui.os, "umask", lambda m: None)
    monkeypatch.setattr(
        ui,
        "run",
        lambda home, ratings: {
            "selected": 15,
            "selected_pairs": {"total": 60, "exact": 0.9},
            "by_slice": {"private": True},
        },
    )
    ui.main()
    assert json.loads(capsys.readouterr().out) == {
        "cases": 15,
        "passages": 60,
        "file": "pilot/review.html",
    }
    for event in (
        "socket.connect",
        "socket.getaddrinfo",
        "socket.bind",
        "socket.sendto",
    ):
        with pytest.raises(PermissionError):
            ui._offline(event, ())


def test_incomplete_report_cannot_publish(tmp_path, monkeypatch):
    from knowgraph import pilot_judge

    data, results = sample()
    data["verified_registry"] = True
    root = tmp_path / "pilot"
    root.mkdir(mode=0o700)
    (root / "version.txt").write_text(data["version"])
    monkeypatch.setattr(ui, "load_version", lambda path: data)

    def load(home, version, alias):
        if alias == "nemo":
            raise FileNotFoundError
        return results[alias]

    monkeypatch.setattr(pilot_judge, "load_result", load)
    with pytest.raises(FileNotFoundError):
        ui.run(tmp_path)
    assert not (root / "review.html").exists() and not (root / "triage.json").exists()


def vi_fixture(folder, monkeypatch, edit=None):
    deck, _, lookup, votes, _ = ui.prepare(*sample())
    packet = {}
    translations = {}
    for i, c in enumerate(deck["cards"]):
        q = f"q{i}"
        translations[q] = c["query"]
        if i < 10:
            c["query"] = packet[q] = (
                "How does the weather change at the lake?"
                if i < 5
                else "湖边的天气有什么变化？"
            )
        for j, p in enumerate(c["passages"]):
            key = f"p{i}_{j}"
            translations[key] = p["text"]
            if i * 4 + j < 40:
                p["lang"] = "en" if i * 4 + j < 20 else "zh-Hans"
                p["text"] = packet[key] = (
                    "Spring brings warm sunlight."
                    if p["lang"] == "en"
                    else "春天的阳光很温暖。"
                )
    deck["deck"] = ui._digest("fixture", deck["cards"])
    if edit:
        edit(translations)

    def save(name, body):
        ui._write(folder / name, body)
        return ui.sha256(body.encode()).hexdigest()

    source = save("review.html", ui.render(deck))
    inputs = save("to-vi.json", ui._json(packet))
    translated = save("vietnamese.json", ui._json(translations))
    monkeypatch.setattr(ui, "ORIGINAL_SHA", source)
    monkeypatch.setattr(ui, "PACKET_SHA", inputs)
    if hasattr(ui, "VI_SHA"):
        monkeypatch.setattr(ui, "VI_SHA", translated)
    save(
        "vietnamese.meta.json",
        ui._json(
            dict(
                original_sha256=source,
                deck=deck["deck"],
                packet_sha256=inputs,
                vietnamese_sha256=translated,
                translated=50,
                unchanged=25,
            )
        ),
    )
    return deck, lookup, votes


def test_vietnamese_view(tmp_path, monkeypatch):
    deck, lookup, _ = vi_fixture(tmp_path, monkeypatch)
    original = deepcopy(deck)
    localized = ui.vietnamese_view(tmp_path, deck)
    assert (
        deck == original and ui.render(deck) == (tmp_path / "review.html").read_text()
    )
    assert len([c for c in localized["cards"] if "original_query" in c]) == 10
    ids = set()
    for i, c in enumerate(localized["cards"]):
        assert c["query"].startswith("Những")
        if i < 10:
            assert c["original_query"] == deck["cards"][i]["query"]
        for j, p in enumerate(c["passages"]):
            ids.add(p["id"])
            assert p["text"].startswith("Tháng ba")
            if p["lang"] != "vi":
                assert p["original_text"] == deck["cards"][i]["passages"][j]["text"]
            else:
                assert "original_text" not in p
    assert ids == lookup.keys()
    page = ui.render(localized)
    assert "Bản dịch máy" in page and "calibration-vi-" in page
    assert (
        "connect-src 'none'" in page
        and "<!--vi-->" not in page
        and "<!--base-->" not in page
    )
    assert (
        ui.sha256((tmp_path / "review.html").read_bytes()).hexdigest()
        == ui.ORIGINAL_SHA
    )


@pytest.mark.parametrize(
    "change",
    [
        lambda v: v.update(q0="English only."),
        lambda v: v.update(q14="Câu hỏi đã sửa"),
        lambda v: v.pop("p3_1"),
        lambda v: v.update(p0_1="Có thêm chữ 春"),
        lambda v: v.update(p2_3=" "),
        lambda v: v.update(unexpected="Dữ liệu thừa"),
    ],
)
def test_translation_rejects_changed_surface(tmp_path, monkeypatch, change):
    deck, _, _ = vi_fixture(tmp_path, monkeypatch, change)
    with pytest.raises(ValueError):
        ui.vietnamese_view(tmp_path, deck)


@pytest.mark.parametrize("name", ["review.html", "to-vi.json", "vietnamese.json"])
def test_translation_rejects_substituted_inputs(tmp_path, monkeypatch, name):
    deck, _, _ = vi_fixture(tmp_path, monkeypatch)
    with (tmp_path / name).open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError):
        ui.vietnamese_view(tmp_path, deck)


def test_translated_grades_kept_separate(tmp_path, monkeypatch):
    original, lookup, votes = vi_fixture(tmp_path, monkeypatch)
    localized = ui.vietnamese_view(tmp_path, original)
    e = exported(original, lookup)
    assert ui.compare(e, original, lookup, votes)["rated"] == 60
    e.update(
        view="vi",
        vietnamese_sha256=localized["vietnamese_sha256"],
        original_ids=list(lookup)[:6],
    )
    e["ratings"][0]["flag"] = True
    e["ratings"][7]["grade"] = None
    result = ui.compare(e, localized, lookup, votes)
    assert result["view"] == "vi" and result["original_rows"] == 6
    for alias in ui.ALIASES:
        assert result["comparisons"][alias]["paired"] == 53
        assert result["original_comparisons"][alias]["paired"] == 5
    with pytest.raises(ValueError):
        ui.compare(e, original, lookup, votes)
    for kwargs in (
        dict(view="original"),
        dict(vietnamese_sha256="other"),
        dict(original_ids=["x"]),
        dict(original_ids=list(lookup)[:1] * 2),
    ):
        with pytest.raises(ValueError):
            ui.compare({**e, **kwargs}, localized, lookup, votes)


def test_vi_runner_preserves_original_and_compares_mixed_progress(
    tmp_path, monkeypatch
):
    from knowgraph import pilot_judge

    folder = tmp_path / "pilot"
    folder.mkdir(mode=0o700)
    deck, lookup, votes = vi_fixture(folder, monkeypatch)
    d, r = sample()
    d["verified_registry"] = True
    (folder / "version.txt").write_text(d["version"])
    for k in r:
        r[k]["model"] = pilot_judge.MODELS[k]
    monkeypatch.setattr(ui, "load_version", lambda path: d)
    monkeypatch.setattr(
        pilot_judge, "load_result", lambda home, version, alias: r[alias]
    )
    monkeypatch.setattr(ui, "prepare", lambda d, r: (deck, {}, lookup, votes, []))
    path = folder / "review.html"
    state = path.stat()
    ui.run(tmp_path, vi=True)
    vi_path = folder / "review-vi.html"
    assert (
        path.stat().st_ino == state.st_ino
        and path.stat().st_mtime_ns == state.st_mtime_ns
    )
    assert vi_path.stat().st_mode & 0o777 == 0o600
    page = vi_path.read_text()
    assert "deck,original_ids,ratings,schema,vietnamese_sha256,view" in page
    aid = exported(deck, lookup)
    aid.update(view="vi", vietnamese_sha256=ui.VI_SHA, original_ids=list(lookup)[:4])
    saved = tmp_path / "old.json"
    saved.write_text(ui._json(aid))
    result = ui.run(tmp_path, saved)
    assert (
        result["original_rows"] == 4 and result["comparisons"]["qwen4"]["paired"] == 56
    )
    assert result["original_comparisons"]["nemo"]["paired"] == 4
