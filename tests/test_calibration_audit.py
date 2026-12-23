"""No model or network access. All answers are synthetic."""

import json

import pytest

from knowgraph import calibration_audit as a
from knowgraph import calibration_audit_packet as p


def fixture():
    items = {}
    for j in range(42):
        i = f"{j:016x}"
        items[i] = dict(
            a={"lang": "en"},
            b={"lang": "vi"},
            control="FFPPDD"[j] if j < 6 else None,
            stratum="synthetic" if j < 6 else "ordinary",
            relation="1:1",
        )
    votes = {k: (v["control"] or "F") for k, v in items.items()}
    return items, votes


def test_vote_identity():
    items, data = fixture()
    raw = json.dumps(data).encode()
    assert a.votes(raw, items) == data
    with pytest.raises(ValueError):
        a.votes(b'{"0000000000000000":"P",' + raw[1:], items)
    with pytest.raises(ValueError):
        a.votes(json.dumps(dict(data, extra="P")).encode(), items)
    with pytest.raises(ValueError):
        a.votes(raw + b"{}", items)
    without = dict(list(data.items())[1:])
    with pytest.raises(ValueError):
        a.votes(json.dumps(without).encode(), items)
    with pytest.raises(ValueError):
        a.votes(json.dumps(dict(without, different="F")).encode(), items)


@pytest.mark.parametrize("code", [True, 1, "p", "D ", "yes", "", None, ["F"]])
def test_invalid_votes_rejected(code):
    items, data = fixture()
    data[next(iter(items))] = code
    with pytest.raises(ValueError):
        a.votes(json.dumps(data).encode(), items)


def test_ci_and_weighting():
    assert a.wilson(0, 0)["rate"] is None
    assert a.wilson(0, 36)["interval"][0] == 0
    assert a.wilson(36, 36)["interval"][1] == 1
    assert a.kappa([]) is None
    assert a.kappa([("F", "F")]) is None
    assert a.kappa([("P", "F"), ("F", "P")]) == -1
    assert a.kappa([("P", "P"), ("U", "U")]) == 1
    assert a.kappa([("P", "P"), ("F", "F"), ("P", "F"), ("F", "P")]) == 0
    assert a.agreement([("F", "F")], True)["kappa_interval"] is None


def test_failed_control_disqualifies_lane_but_raw_stays():
    items, votes = fixture()
    answers = {k: dict(votes) for k in a.LANES}
    answers["sonnet"][next(iter(items))] = "U"
    origins = {k: dict(sha256="a" * 64) for k in a.LANES}
    data = a.aggregate(items, answers, origins, dict.fromkeys(items, []))
    assert data["summary"]["decisions"] == {"held": 36}
    assert data["lanes"]["sonnet"]["controls_correct"] == 5
    assert data["summary"]["qualified"]["overall"]["three_way"] is None
    assert data["summary"]["raw"]["overall"]["three_way"]["agreement"]["count"] == 36
    assert len(data["summary"]["qualified"]["overall"]["pairwise"]) == 1
    assert not a.triage(data["items"])["blind_spots"]


def test_abstain_and_conflict_are_separate():
    items, votes = fixture()
    answers = {k: dict(votes) for k in a.LANES}
    ids = list(items)
    answers["qwen"][ids[6]] = "P"
    answers["bppc"][ids[7]] = "U"
    for lane in a.LANES:
        answers[lane][ids[8]] = "U"
        answers[lane][ids[9]] = "D"
        answers[lane][ids[10]] = "P"
    data = a.aggregate(
        items, answers, dict.fromkeys(a.LANES, {}), dict.fromkeys(items, [])
    )
    assert len(data["items"]) == 36 and not set(ids[:6]) & data["items"].keys()
    assert data["summary"]["decisions"] == {
        "held": 3,
        "full": 31,
        "partial": 1,
        "different": 1,
    }
    assert data["summary"]["reasons"] == {
        "uncertain": 2,
        "disagreement": 1,
        "unanimous": 33,
    }
    assert data["summary"]["raw"] == data["summary"]["qualified"]
    overall = data["summary"]["raw"]["overall"]
    assert overall["three_way"]["agreement"]["count"] == 34
    assert overall["three_way"]["substantive"]["count"] == 33
    assert overall["pairwise"]["qwen-bppc"]["definite"]["n"] == 34
    t = a.triage(data["items"])
    assert len(t["blind_spots"]) == 1 and set(t["held"]) == set(ids[6:9])


def test_missing_lane_is_not_negative():
    items, votes = fixture()
    result = a.aggregate(
        items, {"bppc": votes}, dict.fromkeys(a.LANES, {}), dict.fromkeys(items, [])
    )
    assert result["summary"]["decisions"] == {"held": 36}
    assert result["summary"]["raw"]["overall"]["pairwise"] == {}
    assert all(r["votes"]["sonnet"] is None for r in result["items"].values())


@pytest.mark.parametrize(
    "s",
    [
        "Text here /Users/name",
        "A hidden\u200bcode",
        "Contact via email please",
        "<script>bad</script>",
        "This is text 123456789",
        "https://example.org",
    ],
)
def test_contact_and_path_guard(s):
    with pytest.raises(ValueError):
        p.safe_text(s)


def test_immutable_input_guard(tmp_path):
    folder = tmp_path.resolve()
    folder.chmod(0o700)
    dest = folder / "result"
    a.lock(dest, b"first")
    a.lock(dest, b"first")
    with pytest.raises(ValueError):
        a.lock(dest, b"changed")
    other = folder / "link"
    other.symlink_to(dest)
    with pytest.raises(ValueError):
        p.read(other)
    dest.chmod(0o644)
    with pytest.raises(ValueError):
        p.read(dest)


def test_blinded_flags_are_not_labels():
    assert set(p.risks("hello 33?", "ok")) == {"digits", "question"}
    assert p.risks("abcdefghijk", "x") == ["extent"]
    assert p.risks("Hello?", "好吗？") == []


def test_tampered_report_or_posthoc_lane_refused(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    directory = home / "calibration" / "audit"
    directory.mkdir(mode=0o700, parents=True)
    first = {"version": 1, "summary": {"decisions": {"held": 36}}}
    monkeypatch.setattr(a, "recompute", lambda root: first)
    assert a.publish(home) == first
    assert a.verify_report(home) == first
    monkeypatch.setattr(
        a,
        "recompute",
        lambda root: {"version": 1, "summary": {"decisions": {"full": 36}}},
    )
    with pytest.raises(ValueError):
        a.verify_report(home)
    with pytest.raises(ValueError):
        a.publish(home)


def test_stale_qwen_provenance(tmp_path):
    root = tmp_path.resolve()
    p = root / "qwen-run.json"
    p.write_text('{"model":"unexpected"}')
    p.chmod(0o400)
    with pytest.raises(ValueError):
        a.qwen_provenance(root, {}, {})


def test_control_rows_and_legacy_ids_must_not_enter_ui():
    from knowgraph.calibration_audit_ui import visible_items

    deck = {
        "schema": "knowgraph.reading-check.v1",
        "version": "fake",
        "priority": [],
        "items": [],
    }
    with pytest.raises(ValueError):
        visible_items(deck, {}, {}, {}, "test")
