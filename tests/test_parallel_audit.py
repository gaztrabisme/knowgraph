"""Synthetic checks independent of retrieval, inference, and the owner's corpus."""

import json

import numpy as np
import pytest

from knowgraph import parallel_audit as a


def fixture():
    def span(pid, lang):
        return dict(
            passage_id=pid,
            lang=lang,
            source_sha256="a" * 64,
            start_offset=0,
            end_offset=1,
            work_id="w",
            edition="edition",
            chapter_id="chapter",
            eligible=1,
            group_id="group",
            text=pid,
            title="chapter",
        )

    docs = {"x": span("x", "en"), "y": span("y", "vi")}
    data = {"passages": [dict(v) for v in docs.values()], "slots": [], "edges": []}
    for pid, target in (("x", "y"), ("y", "x")):
        for lang in a.LANGS - {docs[pid]["lang"]}:
            yes = lang == docs[target]["lang"]
            data["slots"].append(
                dict(
                    passage_id=pid,
                    target_lang=lang,
                    certified=0,
                    status="proposed" if yes else "missing",
                    reason="direct_anchor" if yes else "language_absent",
                )
            )
        data["edges"].append(
            dict(
                passage_id=pid,
                target_id=target,
                target_lang=docs[target]["lang"],
                relation="1:1",
                block_id="b",
                cosine=1.0,
                margin=1.0,
                reverse_margin=1.0,
                neighbor_score=0.0,
            )
        )
    return data, docs, {k: np.array([1.0, 0.0]) for k in docs}


def test_reciprocal():
    data, docs, v = fixture()
    report, by_slot, blocks = a.validate(data, docs, v)
    assert report["slots"] == 4 and report["directed"] == 2
    assert by_slot["x", "vi"] == ["y"] and by_slot["y", "en"] == ["x"]
    assert a._sequence(data, docs, v, blocks) == dict(duplicates=0, windows=0)


@pytest.mark.parametrize(
    "mode",
    [
        "asymmetry",
        "missing",
        "certified",
        "script",
        "duplicate",
        "chapter",
        "hash",
        "group",
        "score",
        "relation",
        "work",
        "margin",
    ],
)
def test_rejections(mode):
    data, docs, v = fixture()
    if mode == "asymmetry":
        data["edges"].pop()
    if mode == "missing":
        data["slots"].pop()
    if mode == "certified":
        data["slots"][0]["certified"] = 1
    if mode == "script":
        data["passages"][0]["eligible"] = docs["x"]["eligible"] = 0
    if mode == "duplicate":
        data["edges"].append(data["edges"][0])
    if mode == "chapter":
        data["passages"][0]["chapter_id"] = "other"
    if mode == "hash":
        data["passages"][0]["source_sha256"] = "b" * 64
    if mode == "group":
        data["passages"][0]["group_id"] = "other"
    if mode == "score":
        v["y"] = np.array([0.0, 1.0])
    if mode == "relation":
        data["edges"][0]["relation"] = "1:N"
    if mode == "work":
        data["passages"][0]["work_id"] = docs["x"]["work_id"] = "other"
    if mode == "margin":
        data["edges"][1]["margin"] = data["edges"][0]["reverse_margin"] = 0.9
    with pytest.raises(ValueError):
        _, _, blocks = a.validate(data, docs, v)
        a._sequence(data, docs, v, blocks)


def test_quarantine():
    data, _, _ = fixture()
    view, n, slots = a.released(data, [["x", "y"]])
    assert (n, slots) == (1, 2)
    assert view["edges"] == [] and len(data["edges"]) == 2
    assert [s["reason"] for s in view["slots"]].count("semantic_conflict") == 2


def test_interval_union():
    assert a.intersect(10, 20, [(7, 15), (15, 23), (17, 19)]) == (10, 10, 6)
    assert a.intersect(10, 20, [(7, 15), (16, 23)]) == (9, 10, 6)
    assert a.intersect(10, 20, []) == (0, 10, 0)
    with pytest.raises(ValueError):
        a.intersect(7, 7, [])


def test_blind_data_and_schema():
    b = a.compare_body("en", "A", "vi", "B")
    assert b["response_format"]["type"] == "json_schema"
    body = json.loads(b["messages"][1]["content"])
    assert body.keys() == {"batch", "first", "second"}
    assert body["first"].keys() == {"language", "text"}
    row = dict(
        request_sha256=a.ann._digest(b),
        warnings=[],
        enforcement="json_schema",
        result=dict(batch=body["batch"], decision="topic"),
    )
    assert a._decision(row, b) == "topic"
    row["warnings"] = ["not enforced"]
    with pytest.raises(ValueError):
        a._decision(row, b)


def test_escaping():
    safe = b'<script id="data">{"a":"\\u003c"}</script>'
    assert a._payload(safe) == {"a": "<"}
    with pytest.raises(ValueError):
        a._payload(b'<script id="data">{"a":"<img>"}</script>')
    with pytest.raises(ValueError):
        a._payload(safe + b"<script>test.innerHTML=x</script>", book=True)
