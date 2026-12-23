"""Synthetic transport. No test uses the live daemon or project sources."""

import json
import os
from types import SimpleNamespace
import httpx
import pytest
from knowgraph import pilot_judge as judge


VERSION = judge.ann.PILOT
CASE = dict(
    id="case1",
    query="question",
    language_filter="en",
    candidate_ids=["p1", "p2", "p3", "p4"],
    split="diagnostic",
    approved=False,
    slice="ignore",
    legacy=False,
    synthetic=True,
)
SPANS = {
    p: dict(
        passage_id=p,
        work_id="work",
        chapter_id="chapter",
        edition="edition",
        lang="en",
        text="fiction",
        source_sha256="a" * 64,
        start_offset=0,
        end_offset=7,
    )
    for p in CASE["candidate_ids"]
}
VOTE = dict(grade=2, wording=False, translation=False, authority=True)


def packet(alias="qwen4"):
    return judge._packet(VERSION, alias, CASE, SPANS)


def reply(body):
    sent = json.loads(body["messages"][1]["content"])
    return dict(
        batch=sent["batch"],
        status="answerable",
        ratings={
            key: dict(VOTE, grade=3 if key == "A" else 0) for key in sent["evidence"]
        },
    )


def transport(warn=False, finish="stop", other=False, tools=False):
    def send(request):
        assert request.url == httpx.URL("http://127.0.0.1:8000/v1/chat/completions")
        body = json.loads(request.content)
        return httpx.Response(
            200,
            headers={"Warning": "error"} if warn else {},
            json=dict(
                model="unknown" if other else body["model"],
                choices=[
                    dict(
                        finish_reason=finish,
                        message=dict(
                            content=json.dumps(reply(body)),
                            tool_calls=[{}] if tools else None,
                        ),
                    )
                ],
            ),
        )

    return httpx.Client(base_url=judge.BASE, transport=httpx.MockTransport(send))


def test_blind():
    request, _, ids = packet()
    assert request.keys() == {"model", "messages", "response_format"}
    assert request["response_format"]["type"] == "json_schema"
    assert request["response_format"]["json_schema"]["strict"]
    data = json.loads(request["messages"][1]["content"])
    assert data.keys() == {"batch", "query", "language_filter", "evidence"}
    assert all(
        v.keys() == {"work_id", "chapter_id", "edition", "lang", "text"}
        for v in data["evidence"].values()
    )
    assert packet() == packet()
    assert packet("nemo")[2] != ids
    assert packet("nemo")[0]["messages"][0] == request["messages"][0]


@pytest.mark.parametrize(
    "field,value",
    [
        ("grade", True),
        ("grade", 4),
        ("grade", -1),
        ("grade", "2"),
        ("wording", 0),
        ("authority", "no"),
        ("extra", False),
    ],
)
def test_bad_vote(field, value):
    body, cid, letters = packet()
    data = reply(body)
    data["ratings"]["B"][field] = value
    with pytest.raises(ValueError):
        judge._decode(json.dumps(data), data["batch"], cid, letters)


def test_strict_decisions():
    body, cid, letters = packet()
    x = reply(body)

    def decode(data):
        return judge._decode(json.dumps(data), x["batch"], cid, letters)

    assert decode(x)["status"] == "ok"
    assert decode(dict(x, status="uncertain", ratings=None))["status"] == "abstain"
    for bad in (
        dict(x, batch="wrong"),
        dict(x, status="uncertain"),
        dict(x, status="unanswerable"),
        dict(x, ratings={}),
        dict(x, other=False),
        dict(x, ratings={**x["ratings"], "X": VOTE}),
    ):
        with pytest.raises(ValueError):
            decode(bad)
    with pytest.raises(ValueError):
        judge._decode('{"batch":0,' + json.dumps(x)[1:], x["batch"], cid, letters)


def test_transport():
    with transport() as client:
        row = judge._request(client, *packet())
        judge._validate(row, *packet())
        assert (
            row["meta"]["warnings"] == []
            and row["meta"]["enforcement"] == "json_schema"
        )
        assert "fiction" not in json.dumps(row)
        row["ratings"][0]["passage_id"] = "other"
        with pytest.raises(ValueError):
            judge._validate(row, *packet())
    with transport(finish="length") as client:
        assert judge._request(client, *packet())["status"] == "invalid"
    for key in ("warn", "other", "tools"):
        with transport(**{key: True}) as client, pytest.raises(ValueError):
            judge._request(client, *packet())


def test_evidence(monkeypatch, tmp_path):
    cases = [dict(CASE, id=str(i)) for i in range(50)]
    monkeypatch.setattr(
        judge.ann,
        "load_version",
        lambda path: dict(
            cases=cases,
            spans=list(SPANS.values()),
            verified_registry=True,
            synthetic=True,
            judgments=[],
        ),
    )
    orig = {k: dict(x) for k, x in SPANS.items()}
    monkeypatch.setattr(judge.ann, "_source_rows", lambda home, wanted: orig)
    assert len(judge._inputs(tmp_path, VERSION)[0]) == 50
    orig["p1"]["edition"] = "modified"
    with pytest.raises(ValueError):
        judge._inputs(tmp_path, VERSION)
    orig["p1"] = SPANS["p1"]
    cases[0]["legacy"] = True
    with pytest.raises(ValueError):
        judge._inputs(tmp_path, VERSION)


def test_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "_client", transport)
    monkeypatch.setattr(judge, "_ready", lambda *x: {"workers": 1})
    monkeypatch.setattr(judge, "_inputs", lambda *x: ([CASE], SPANS))
    first = judge._run(tmp_path, "qwen4", 1, VERSION)
    path = tmp_path / "pilot" / "judges" / VERSION / "qwen4.json"
    assert os.stat(path).st_mode & 0o777 == 0o400
    with pytest.raises(FileExistsError):
        judge._write(path, first)
    monkeypatch.setattr(judge, "_client", lambda: pytest.fail("unexpected request"))
    assert judge._run(tmp_path, "qwen4", 1, VERSION) == first
    path.chmod(0o600)
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError):
        judge.load_result(tmp_path, VERSION, "qwen4")
    with pytest.raises(ValueError):
        judge.load_result(tmp_path, "../x", "qwen4")


def test_busy():
    def get(path):
        if path == "/v1/models":
            data = {"data": [dict(id=judge.MODELS["nemo"], max_model_len=65536)]}
        else:
            data = dict(active_requests=1, waiting_requests=0, models_loading=0)
        return httpx.Response(
            200, request=httpx.Request("GET", "http://127.0.0.1"), json=data
        )

    with pytest.raises(RuntimeError):
        judge._ready(SimpleNamespace(get=get), "nemo", 1)


def test_interrupted_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "_client", transport)
    monkeypatch.setattr(judge, "_ready", lambda *args: {"workers": 1})
    monkeypatch.setattr(
        judge, "_inputs", lambda *args: ([CASE, dict(CASE, id="case2")], SPANS)
    )
    real = judge._request
    requests = []

    def attempt(client, body, cid, letters):
        if cid == "case2" and "case2" not in requests:
            requests.append(cid)
            raise RuntimeError("interrupted")
        requests.append(cid)
        return real(client, body, cid, letters)

    monkeypatch.setattr(judge, "_request", attempt)
    with pytest.raises(RuntimeError):
        judge._run(tmp_path, "qwen4", 1, VERSION)
    with pytest.raises(FileNotFoundError):
        judge.load_result(tmp_path, VERSION, "qwen4")
    out = judge._run(tmp_path, "qwen4", 1, VERSION)
    assert len(out["results"]) == 2
    assert requests.count("case1") == 1
    assert requests.count("case2") == 2


def test_nonpilot():
    with pytest.raises(ValueError):
        judge._inputs(None, "a" * 64)
    with pytest.raises(ValueError):
        judge.load_result(None, VERSION, "unsupported")


def test_only_private_physical_target(tmp_path):
    unsafe = tmp_path / "unsafe"
    unsafe.mkdir()
    unsafe.chmod(0o755)
    with pytest.raises(ValueError):
        judge._private(unsafe)
    linked = tmp_path / "alias"
    linked.symlink_to(unsafe, target_is_directory=True)
    with pytest.raises(ValueError):
        judge._private(linked)


def test_environment_endpoint_ignored(monkeypatch):
    monkeypatch.setenv("OMLX_ENDPOINT", "https://invalid.example")
    monkeypatch.setenv("OMLX_API_KEY", "test-placeholder")
    with judge._client() as c:
        assert str(c.base_url) == "http://127.0.0.1:8000"
        assert not c.trust_env and not c.follow_redirects
