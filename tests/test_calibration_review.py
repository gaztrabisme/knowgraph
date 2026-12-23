"""Synthetic blinded review and voluntary, evidence-bound answer files."""

from collections import Counter
from copy import deepcopy
import json

import pytest
from knowgraph import calibration_review as review, calibration_review_aids as aids


def span(lang, name):
    text = {
        "en": "The rain stopped by the lake.",
        "vi": "Mưa đã tạnh bên bờ hồ.",
        "zh-Hans": "湖边的雨停了。",
    }[lang]
    return dict(
        unit_id=name,
        lang=lang,
        work_id="lake-notes",
        edition="2026",
        chapter_id="spring",
        source_sha256="f" * 64,
        start_offset=0,
        end_offset=len(text),
        text=text,
        kind="prose",
        url=None,
        recovered=False,
        provenance=None,
    )


def inputs():
    m = dict(
        blind_sha256="b" * 64,
        rubric_sha256="c" * 64,
        snapshot_sha256="d" * 64,
        quarantine_sha256="e" * 64,
    )
    report = dict(
        blind_sha256=m["blind_sha256"], rubric_sha256=m["rubric_sha256"], items={}
    )
    public = {}
    choices = {}
    translations = {}
    for i in range(36):
        labels = (("vi", "en"), ("vi", "zh-Hans"), ("en", "zh-Hans"))[i // 12]
        k = f"{i:016x}"
        pair = tuple(span(lg, f"s-{k}-{lg}") for lg in labels)
        public[k] = pair
        extra = {pair[1]["unit_id"]: span("vi", "s-extra")} if i >= 24 else {}
        choices[k] = aids.choose(pair, extra)
        for d in choices[k]:
            if d["mode"] == "machine":
                translations[d["key"]] = "Cơn mưa đã ngừng bên hồ."
        report["items"][k] = dict(
            status="held" if i % 12 in (4, 7) else "full",
            votes={"never-expose": "F"},
            reason="lane_failed",
        )
    m["items"] = {k: {} for k in public}
    return m, public, choices, translations, report


def fixture():
    return review.build_deck(*inputs())


def test_owner_and_specialist_separation():
    deck = fixture()
    assert deck == fixture()
    assert len(deck["items"]) == 36 and len(deck["priority"]) == 9
    quick = [s for s in deck["items"] if s["id"] in deck["priority"]]
    assert len([s for s in quick if s["reader"]]) == 3
    assert len([s for s in deck["items"] if s["reader"]]) == 12
    for row in deck["items"]:
        assert row["reader"] == (
            {"vi", "en"} == {s["original"]["lang"] for s in row["sides"]}
        )
    assert Counter(s["mode"] for r in deck["items"] for s in r["sides"]) == dict(
        machine=36, native=24, witness=12
    )
    raw = review.render(deck)
    assert all(
        k not in raw
        for k in (
            "never-expose",
            "lane_failed",
            "localStorage",
            "fetch(",
            "document.write",
            "innerHTML",
        )
    )
    assert "connect-src 'none'" in raw and "base-uri 'none'" in raw and "%%" not in raw
    assert all(set(r) == {"reader", "sides", "id"} for r in deck["items"])


def test_identity_change_and_markup_safety():
    a = inputs()
    d = review.build_deck(*a)
    attack = "</script><script>bad()</script>"
    a[1][next(iter(a[1]))][0]["text"] = attack
    x = review.build_deck(*a)
    assert x["version"] != d["version"] and attack not in review.render(x)
    assert d["version"] != review.build_deck(*a)["version"]
    a[4]["rubric_sha256"] = "old"
    with pytest.raises(ValueError):
        review.build_deck(*a)


def test_aid_never_recycles_the_other_member():
    src = span("vi", "v")
    target = span("en", "e")
    assert [m["mode"] for m in aids.choose([src, target], {"e": src})] == [
        "native",
        "machine",
    ]
    assert [
        m["mode"]
        for m in aids.choose([src, target], {"e": {**src, "unit_id": "other"}})
    ] == ["native", "machine"]
    assert [
        m["mode"]
        for m in aids.choose([target, span("zh-Hans", "h")], {"e": src, "h": src})
    ] == ["witness", "machine"]


def valid(deck):
    owner = next(r["id"] for r in deck["items"] if r["reader"])
    specialist = next(r["id"] for r in deck["items"] if not r["reader"])
    return dict(
        schema=deck["schema"],
        version=deck["version"],
        answers=[
            dict(id=owner, role="reader", value="meaning", originals=False),
            dict(id=owner, role="bilingual", value="U", originals=True),
            dict(id=specialist, role="bilingual", value="later", originals=False),
        ],
    )


def test_validation_partial_answers_are_not_labels():
    deck = fixture()
    p = valid(deck)
    assert review.validate(p, deck) == dict(checked=3, reader=1, bilingual=1, skipped=1)
    assert review.validate({**p, "answers": []}, deck) == {"checked": 0}
    for field in ("version", "schema"):
        with pytest.raises(ValueError):
            review.validate({**p, field: "old"}, deck)
    with pytest.raises(ValueError):
        review.validate({**p, "answers": p["answers"] * 2}, deck)
    with pytest.raises(ValueError):
        review.validate({**p, "approve": True}, deck)
    for i, change in [
        (0, dict(id=p["answers"][2]["id"])),
        (0, dict(value="F")),
        (0, dict(originals=1)),
        (1, dict(originals=False)),
        (2, dict(role="owner")),
        (2, dict(id="unknown")),
        (1, dict(certified=True)),
    ]:
        bad = deepcopy(p)
        bad["answers"][i].update(change)
        with pytest.raises(ValueError):
            review.validate(bad, deck)


def test_validation_offline(tmp_path, monkeypatch):
    deck = fixture()
    monkeypatch.setattr(review, "packet", lambda _: deck)
    assert review.run(tmp_path)["expert_priority"] == 9
    p = tmp_path / "calibration/review-vi-v1.html"
    assert p.stat().st_mode & 0o077 == 0
    out = tmp_path / "download.json"
    out.write_text(json.dumps(valid(deck)))
    old = out.read_bytes()
    assert review.run(tmp_path, out)["checked"] == 3 and out.read_bytes() == old
    assert len(list(p.parent.iterdir())) == 1
    out.write_text('{"answers":[], ' + old.decode()[1:])
    with pytest.raises(ValueError):
        review.run(tmp_path, out)
    out.write_bytes(old)
    p.write_text("stale")
    with pytest.raises(ValueError):
        review.run(tmp_path, out)


def test_translation_constraints_and_proof():
    data = aids.body(aids.CONTROL)
    assert set(data) == {"model", "messages", "response_format"}
    assert data["response_format"]["type"] == "json_schema"
    assert data["response_format"]["json_schema"]["strict"] is True
    assert aids.safe("Có 7 cái ghế.", aids.CONTROL[0][1])
    for x in (
        "Có 8 cái ghế.",
        "Ghế 7 <script>",
        "Ghế 7 龍",
        "7 chairs.",
        "7 ghế https://a",
    ):
        assert not aids.safe(x, aids.CONTROL[0][1])
    row = dict(
        model=data["model"],
        request_sha256=aids.ann._digest(data),
        enforcement="json_schema",
        warnings=[],
        translations=["Có 7 cái ghế.", "Có 4 cuốn sách."],
    )
    assert aids.validate(row, aids.CONTROL) == row["translations"]
    for bad in [
        dict(model="other"),
        dict(warnings=["ignored"]),
        dict(translations=["different"]),
        dict(enforcement="none"),
        dict(request_sha256="x"),
    ]:
        with pytest.raises(ValueError):
            aids.validate({**row, **bad}, aids.CONTROL)


def test_blinded_selection_matches_frozen_audit():
    inputs_ = inputs()
    inputs_[-1]["summary"] = dict(triage={"held": [], "blind_spots": []})
    with pytest.raises(ValueError):
        review.build_deck(*inputs_)


def test_controlled_repair_withholds_unreadable_lines(monkeypatch):
    jobs = {"id": ("en", "A sunny morning.")}
    responses = iter([["7 chiếc ghế", "4 cuốn sách"], [None], ["7 chiếc ghế", None]])
    monkeypatch.setattr(aids, "cached", lambda *args: next(responses))
    assert aids.translations(None, jobs) == {"id": None}
    responses = iter(
        [["7 chiếc ghế", "4 cuốn sách"], [None], [None, "Buổi sáng đầy nắng."]]
    )
    with pytest.raises(ValueError):
        aids.translations(None, jobs)


def test_reading_aid_must_match_request_and_return_without_warnings():
    import httpx

    def reply(request):
        payload = json.loads(request.content)
        response = {
            "token": json.loads(payload["messages"][1]["content"])["token"],
            "line0": "Có 7 cái ghế.",
            "line1": "Có 4 cuốn sách.",
        }
        return httpx.Response(
            200,
            headers=headers,
            json=dict(
                model=model,
                choices=[
                    dict(
                        finish_reason="stop", message=dict(content=json.dumps(response))
                    )
                ],
            ),
        )

    with httpx.Client(
        transport=httpx.MockTransport(reply), base_url=aids.BASE
    ) as client:
        model = aids.runner.MODELS["qwen4"]
        headers = {}
        assert all(aids.request(client, aids.CONTROL)["translations"])
        headers = {"Warning": "ignored"}
        with pytest.raises(ValueError):
            aids.request(client, aids.CONTROL)
        headers, model = {}, "unknown"
        with pytest.raises(ValueError):
            aids.request(client, aids.CONTROL)
