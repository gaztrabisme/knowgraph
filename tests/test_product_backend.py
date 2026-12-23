"""Synthetic requests only. No sockets, providers or live notebook contents."""

import json

import pytest
from fastapi.testclient import TestClient

from knowgraph.conversations import CONSENT
from knowgraph.partner import Partner
from knowgraph.web import create_app

URL = "http://127.0.0.1:8787"
SECRET = "s" * 52
A = "a" * 64
B = "b" * 64
OWNER = "c" * 64


class Source:
    def __init__(self):
        self.queries = []
        self.rows = []
        for lang, template in (("en", "Spring rain"), ("vi", "Mưa mùa xuân")):
            for i in range(8):
                text = f"{template} {i}" if i < 6 else f"New York {i}"
                self.rows.append(
                    dict(
                        collection="study_partner",
                        lang=lang,
                        passage_id=f"p.{lang}.{i}",
                        work_id="sample",
                        chapter_id="first",
                        edition="edition",
                        title="Sample",
                        source_sha256="d" * 64,
                        start_offset=i * 100,
                        end_offset=i * 100 + len(text),
                        text=text,
                        score=1 / (i + 1),
                    )
                )

    def search(self, query, language, **kw):
        self.queries.append(query)
        return [dict(x) for x in self.rows if x["lang"] == language]

    def read_chunk(self, pid, **kw):
        return next((x for x in self.rows if x["passage_id"] == pid), None)

    def get_chapter(self, *args, **kw):
        return self.rows


def client(partner, **opts):
    return TestClient(
        create_app(partner, **opts), base_url=URL, client=("127.0.0.1", 9876)
    )


def headers(pid, role="tester"):
    return {"X-Study-Principal": pid, "X-Study-Role": role, "X-Study-Gateway": SECRET}


def post(c, h, path, status=200, **body):
    response = c.post("/api/" + path, headers=h, json=body)
    assert response.status_code == status, (path, response.status_code)
    return response.json()


def consent(c, h):
    assert post(c, h, "consent", accept=True, version=CONSENT)["consent"]


@pytest.fixture
def reader(tmp_path, monkeypatch):
    monkeypatch.delenv("KNOWGRAPH_CONTEXT_HOME", raising=False)
    return Partner(
        tmp_path.resolve(),
        retrieval=Source(),
        select=lambda _, prompt: dict(
            card=1,
            focus="word",
            first=json.loads(prompt)["passages"][0]["text"].split()[0],
            second="",
        ),
    )


def local(c):
    return {"Origin": URL, "X-Study-Token": c.get("/api/state").json()["token"]}


def test_thread_references_and_scope(reader):
    with client(reader) as c:
        h = local(c)
        r = post(c, h, "turn", text="Spring rain", lang="en")
        assert len(r["cards"]) == 4 and r["status"] == "verified"
        assert all(v["lang"] == "en" for v in r["cards"])
        ref = dict(conversation_id=r["conversation_id"], turn_id=r["turn_id"])
        mark = dict(ref, passage_id=r["cards"][1]["passage_id"])
        post(c, h, "bookmark", save=True, **mark)
        page = post(c, h, "context", **mark)
        assert page["before"] and page["after"] and not page["parallels"]
        assert (
            post(c, h, "conversations", query="rain")["conversations"][0]["count"] == 1
        )
        t = post(
            c, h, "turn", text="more", lang="en", conversation_id=r["conversation_id"]
        )
        assert t["reply_to"] == r["turn_id"] and len(t["cards"]) == 2
        r2 = post(c, h, "turn", text="new york", lang="en")
        assert not r2["reply_to"]
        post(
            c,
            h,
            "turn",
            422,
            text="more",
            conversation_id=r2["conversation_id"],
            reply_to=r["turn_id"],
        )
        post(
            c,
            h,
            "feedback",
            422,
            flag="irrelevant",
            turn_id=r["turn_id"],
            conversation_id=r2["conversation_id"],
        )
        post(c, h, "context", 422, **dict(mark, conversation_id=r2["conversation_id"]))
        post(c, h, "bookmark", 422, **dict(mark, turn_id=t["turn_id"]), save=True)
        assert not reader.memory.events()
    with client(Partner(reader.home, retrieval=Source())) as c:
        h = local(c)
        row = post(c, h, "conversation", conversation_id=r["conversation_id"])
        assert [item["turn_id"] for item in row["turns"]] == [
            r["turn_id"],
            t["turn_id"],
        ]
        assert c.get("/api/bookmarks").json()["bookmarks"][0]["card"] == r["cards"][1]
        post(c, h, "conversation/delete", conversation_id=r["conversation_id"])
        assert not c.get("/api/bookmarks").json()["bookmarks"]
        post(c, h, "context", 422, **mark)


@pytest.mark.parametrize(
    "lang,text,correction,unclear",
    [
        (
            "vi",
            "Mưa mùa xuân",
            "Không phải đoạn này. Tôi đang nghĩ đến bài giảng ở New York…",
            "Không phải đoạn này.",
        ),
        ("en", "Spring rain", "No, I meant New York", "Not this passage."),
    ],
)
def test_correction_and_trace(reader, lang, text, correction, unclear):
    with client(reader) as c:
        h = local(c)
        row = post(c, h, "search", text=text, lang=lang)
        cid = row["conversation_id"]
        ref = dict(conversation_id=cid, turn_id=row["turn_id"])
        tr = dict(conversation_id=cid, trace_id=row["trace_id"])
        updated = post(c, h, "turn", conversation_id=cid, lang=lang, text=correction)
        assert updated["action"] == "correction" and len(updated["cards"]) == 2
        assert (
            "New York" in reader.retrieval.queries[-1]
            and text not in reader.retrieval.queries[-1]
        )
        clarify = post(
            c, h, "feedback", flag="correction", text=unclear, refine=True, **ref
        )
        assert clarify["clarify"] and not clarify["turn"]["cards"]
        fixed = post(
            c, h, "feedback", flag="missing", text="New York", refine=True, **ref
        )
        assert fixed["turn"]["cards"] == updated["cards"]
        conv = post(c, h, "conversation", conversation_id=cid)
        assert (
            conv["turns"][0]["cards"] == row["cards"]
            and len(conv["turns"][0]["feedback"]) == 3
        )
        record = post(c, h, "trace", **tr)
        assert len(record["candidates"]) == 8 and len(record["citations"]) == 4
        assert text not in json.dumps(record, ensure_ascii=False)
        replay = post(c, h, "replay", **tr)
        assert replay["cards"] == row["cards"] and replay["turn_id"] != row["turn_id"]
        post(c, h, "trace/delete", **tr)
        post(c, h, "trace", 422, **tr)
        with reader.memory._db() as db:
            db.execute("update traces set created_at='2000'")
        post(c, h, "trace/purge")
        assert all(
            t["trace_id"] is None
            for t in post(c, h, "conversation", conversation_id=cid)["turns"]
        )


def test_consent_and_owner_review(reader):
    reader.memory.record("s", "private owner statement", "ok", [])
    with client(reader) as mac, client(reader, gateway_secret=SECRET) as c:
        mh = local(mac)
        a, b = headers(A), headers(B)
        assert c.get("/api/state").status_code == 401
        for h in (a, b):
            state = c.get("/api/state", headers=h).json()
            assert (
                state["consent_required"]
                and not state["token"]
                and not state["history"]
            )
            post(c, h, "conversations", 403)
            post(c, h, "consent", 422, accept=True, version="old")
            post(c, h, "consent", 422, accept=True)
            consent(c, h)
            for path in (
                "trace",
                "replay",
                "trace/delete",
                "trace/purge",
                "admin",
                "admin/reader",
                "consolidate",
                "decide",
            ):
                post(c, h, path, 403)
        post(c, a, "turn", 422, text="spring", user_id=B)
        post(c, a, "preferences", display_name="A", lang="en")
        row = post(c, a, "turn", text="Spring rain", lang="en")
        ref = dict(conversation_id=row["conversation_id"], turn_id=row["turn_id"])
        note = post(c, a, "reflection", text="Rain reader A only", **ref)
        post(c, a, "feedback", flag="context", text="Reader A context", **ref)
        post(
            c, a, "bookmark", save=True, passage_id=row["cards"][0]["passage_id"], **ref
        )
        assert post(c, a, "turn", text="rain", lang="en")["reflections"] == [note]
        assert not post(c, b, "turn", text="rain", lang="en")["reflections"]
        assert not c.get("/api/bookmarks", headers=b).json()["bookmarks"]
        assert not c.get("/api/reflections", headers=b).json()["reflections"]
        assert (
            c.get("/api/state", headers=b).json()["preferences"]["display_name"] == ""
        )
        post(c, b, "reflection/delete", 422, id=note["id"])
        post(c, b, "feedback", 422, flag="context", text="reader b", **ref)
        post(c, b, "conversation", 422, conversation_id=row["conversation_id"])
        post(c, b, "conversation/delete", 422, conversation_id=row["conversation_id"])
        post(mac, {}, "admin", 403)
        post(mac, mh, "admin/reader", 404, id="../a")
        stats = post(mac, mh, "admin")
        assert len(stats["readers"]) == 2 and stats["insights"] == [
            {"flag": "context", "count": 1}
        ]
        review = post(mac, mh, "admin/reader", id=A)
        assert review["reflections"] == [note] and review["bookmarks"]
        assert "private owner statement" not in str(review)
        assert "Reader A context" in str(review)
        assert any(t["trace"] for x in review["conversations"] for t in x["turns"])
        post(c, a, "consent", accept=False)
        post(mac, mh, "admin/reader", 404, id=A)
        assert not post(mac, mh, "admin")["insights"]
        post(c, a, "conversations", 403)
        post(c, a, "account/delete", confirm=True)
        consent(c, a)
        assert not post(c, a, "conversations")["conversations"]
        assert not c.get("/api/reflections", headers=a).json()["reflections"]
        assert post(c, b, "conversations")["conversations"]


def test_gateway_binding_and_restart(reader):
    with pytest.raises(ValueError):
        create_app(reader, gateway_secret="")
    with (
        client(reader) as mac,
        client(reader, gateway_secret=SECRET, gateway_owner=OWNER) as c,
    ):
        mh = local(mac)
        for h in (
            headers(".."),
            headers(OWNER),
            headers(A, "owner"),
            headers(A, "admin"),
            dict(headers(A), **{"X-Study-Gateway": "wrong"}),
        ):
            assert c.get("/api/state", headers=h).status_code == 401
        assert mac.get("/api/state", headers=headers(A)).status_code == 403
        owner = headers(OWNER, "owner")
        post(c, owner, "admin", 403)
        post(c, owner, "account/delete", 403, confirm=True)
        row = post(mac, mh, "turn", text="Mưa")
        assert post(c, owner, "conversation", conversation_id=row["conversation_id"])[
            "turns"
        ]
        consent(c, headers(A))
        post(c, headers(A), "conversation", 422, conversation_id=row["conversation_id"])
        a = post(c, headers(A), "turn", text="Mưa")
    with client(reader, gateway_secret=SECRET, gateway_owner=OWNER) as c:
        assert post(
            c, headers(A), "conversation", conversation_id=a["conversation_id"]
        )["turns"]
        post(
            c,
            headers(OWNER, "owner"),
            "conversation",
            422,
            conversation_id=a["conversation_id"],
        )
        root = reader.home / "readers/tester"
        (root / B).symlink_to(root / A)
        assert c.get("/api/state", headers=headers(B)).status_code == 422


def test_model_context_scoped_and_no_free_text(reader):
    calls = []

    def select(_, prompt):
        raw = json.loads(prompt)
        calls.append(raw)
        return dict(card=1, focus="context", first="rain", second="")

    reader.select = select
    with client(reader, gateway_secret=SECRET) as c:
        a, b = headers(A), headers(B)
        for h in (a, b):
            consent(c, h)
        note = post(c, a, "reflection", text="Rain note alpha")
        one = post(c, a, "turn", text="Spring rain", lang="en")
        assert one["status"] == "verified" and one["terms"] == ["rain"]
        assert one["reflections"] == [note]
        assert calls[-1]["notes"] == [note["text"]] and not calls[-1]["prior"]
        post(
            c, a, "turn", conversation_id=one["conversation_id"], text="more", lang="en"
        )
        assert calls[-1]["prior"][0]["reader"] == "Spring rain"
        post(c, b, "turn", text="Spring rain", lang="en")
        assert calls[-1]["prior"] == calls[-1]["notes"] == []
        post(c, a, "reflection/delete", id=note["id"])
        post(c, a, "turn", text="Spring rain", lang="en")
        assert calls[-1]["prior"] == calls[-1]["notes"] == []
        n = len(calls)
        post(c, b, "search", text="Spring rain", lang="en")
        assert len(calls) == n
        reader.select = lambda *_: dict(
            card=1, focus="word", first="unsupported instruction", second=""
        )
        hold = post(c, b, "turn", text="rain", lang="en")
        assert hold["status"] == "invalid_choice" and hold["retries"] == 2
        assert "unsupported instruction" not in str(hold)

        def offline(*_):
            raise OSError("private error")

        reader.select = offline
        failed = post(c, b, "turn", text="rain", lang="en")
        assert failed[
            "status"
        ] == "provider_unavailable" and "private error" not in str(failed)


def test_regression_review_and_purge(reader):
    from knowgraph import regression
    from knowgraph.conversations import Conversations

    ledger = Conversations(reader)
    row = ledger.turn("Spring rain", lang="en")
    for _ in range(6):
        ledger.feedback(
            row["conversation_id"],
            row["turn_id"],
            "missing",
            text="New York",
            refine=True,
        )
    result = regression.review(reader.memory, reader.memory.root, owner=reader)
    assert result == dict(failures={}, held=0, proposed=4)
    assert (
        regression.review(reader.memory, reader.memory.root, owner=reader)["proposed"]
        == 2
    )
    assert (
        regression.review(reader.memory, reader.memory.root, owner=reader)["proposed"]
        == 0
    )
    cases = regression.proposals(reader.memory)
    assert len(cases) == 6 and all(c["observed"]["corrected_reproduced"] for c in cases)
    assert "New York" not in str(cases)
    with client(reader) as c:
        h = local(c)
        item = c.get("/api/state").json()["proposals"][0]
        assert post(c, h, "decide", id=item["id"], approve=True)["ok"]
        assert not post(c, h, "decide", id=item["id"], approve=True)["ok"]
    assert not reader.memory.events() and not (reader.memory.root / "state").exists()
    ledger.delete(row["conversation_id"])
    with ledger.db() as db:
        assert all(
            db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] == 0
            for t in ("turns", "chats", "feedback", "traces", "regression")
        )


def test_no_cached_stale_evidence_or_sensitive_exception(reader):
    with client(reader) as c:
        h = local(c)
        old = post(c, h, "turn", text="Spring rain", lang="en")
        card = old["cards"][0]
        reader.retrieval.rows[0]["text"] = "Changed quote"
        post(
            c,
            h,
            "context",
            422,
            turn_id=old["turn_id"],
            conversation_id=old["conversation_id"],
            passage_id=card["passage_id"],
        )

        def missing(*args, **kwargs):
            raise RuntimeError("credential sample")

        reader.retrieval.search = missing
        held = post(c, h, "turn", text="Spring rain", lang="en")
        assert held["status"] == "index_unavailable" and not held["cards"]
        trace = post(
            c,
            h,
            "trace",
            trace_id=held["trace_id"],
            conversation_id=held["conversation_id"],
        )
        assert "credential sample" not in str(trace)
        assert post(c, h, "trace/purge")["deleted"] == 2
        assert post(c, h, "trace/purge")["deleted"] == 0


def test_suppressed_sentence_edges_never_displayed():
    from knowgraph.study_evidence import _parallels

    src = dict(Source().rows[0], unit_id="source")
    target = dict(Source().rows[8], unit_id="target")
    proof = dict(unit_id="source", target_id="target", relation="1:1")
    slot = dict(
        status="proposed",
        reason="aligned",
        certified=False,
        targets=[target],
        evidence=[proof],
        cross_work=False,
    )
    entries = [dict(source=src, slots={"vi": slot})]
    assert not _parallels(entries, src, {"en"})
    assert _parallels(entries, src, {"vi"})[0]["confirmed"] is False
    for key, value in [
        ("status", "withheld"),
        ("certified", True),
        ("targets", [dict(target, lang="zh-Hant")]),
        ("targets", [dict(target, work_id="wrong")]),
        ("evidence", [dict(proof, target_id="other")]),
    ]:
        assert not _parallels(
            [dict(source=src, slots={"vi": dict(slot, **{key: value})})], src, {"vi"}
        )


def test_deferred_evidence_consistency_and_dropped_sessions(reader):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    started = threading.Event()
    done = threading.Event()

    def blocking(_, prompt):
        started.set()
        assert done.wait(5)
        return dict(option=1, focus="word")

    reader.select = blocking
    with client(reader, gateway_secret=SECRET) as c, ThreadPoolExecutor(2) as pool:
        a, b = headers(A), headers(B)
        consent(c, a)
        consent(c, b)
        body = post(c, a, "turn", lang="en", text="Spring rain", defer=True)
        assert body["status"] == "pending" and body["cards"] and not started.is_set()
        ref = dict(conversation_id=body["conversation_id"], turn_id=body["turn_id"])
        post(c, b, "continue", 422, **ref)
        pending = pool.submit(post, c, a, "continue", 422, **ref)
        assert started.wait(3)
        try:
            # A slow model must not block other studies, account actions, or revocation.
            assert post(c, b, "search", lang="en", text="Spring rain")["cards"]
            post(c, a, "consent", accept=False)
        finally:
            done.set()
        pending.result(timeout=3)
        consent(c, a)
        result = post(c, a, "continue", **ref)
        assert result["status"] == "verified" and result["turn_id"] == ref["turn_id"]
        assert (
            result["trace_id"] == body["trace_id"]
            and result["terms"][0] in result["cards"][0]["text"]
        )
        post(c, a, "continue", 422, **ref)
        corrected = post(
            c,
            a,
            "feedback",
            flag="correction",
            text="New York",
            refine=True,
            defer=True,
            **ref,
        )
        assert corrected["turn"]["status"] == "pending"
        reader.retrieval.rows[6]["text"] = "Changed"
        post(c, a, "continue", 422, **dict(ref, turn_id=corrected["turn"]["turn_id"]))


def test_tester_dream_consent_categories_and_deletion(reader):
    with client(reader) as mac, client(reader, gateway_secret=SECRET) as c:
        mh = local(mac)
        for pid in (A, B):
            h = headers(pid)
            consent(c, h)
            post(c, h, "admin/replay", 403, id=pid)
            post(c, h, "admin/decision", 403, id=pid)
            turn = post(c, h, "search", text="rain", lang="en")
            post(
                c,
                h,
                "feedback",
                conversation_id=turn["conversation_id"],
                turn_id=turn["turn_id"],
                flag="alignment",
            )
        assert post(mac, mh, "admin")["recurring"] == [
            dict(category="alignment", count=2, readers=2)
        ]
        post(mac, {}, "admin/replay", 403, id=A)
        assert post(mac, mh, "admin/replay", id=A)["proposed"] == 1
        case = post(mac, mh, "admin/reader", id=A)["cases"][0]
        assert case["observed"]["category"] == "alignment"
        assert not post(
            mac, mh, "admin/decision", id=B, case_id=case["id"], approve=True
        )["ok"]
        post(c, headers(A), "consent", accept=False)
        assert not post(mac, mh, "admin")["recurring"]
        post(mac, mh, "admin/decision", 404, id=A, case_id=case["id"], approve=True)
        post(mac, mh, "admin/replay", 404, id=A)
        consent(c, headers(A))
        assert post(mac, mh, "admin/decision", id=A, case_id=case["id"], approve=True)[
            "ok"
        ]
        assert not post(mac, mh, "admin/reader", id=A)["cases"]
        post(c, headers(A), "account/delete", confirm=True)
        post(mac, mh, "admin/reader", 404, id=A)


def test_wire_schema_enforcement_and_deadline(monkeypatch):
    from knowgraph import goose
    import httpx
    import time

    def mock(data, headers=None):
        def request(req):
            parsed = json.loads(req.content)
            assert set(parsed) == {"model", "messages", "stream", "response_format"}
            assert parsed["response_format"]["type"] == "json_schema"
            assert parsed["response_format"]["json_schema"]["strict"] is True
            return httpx.Response(
                200,
                text=data,
                headers={"content-type": "text/event-stream", **(headers or {})},
            )

        return httpx.Client(transport=httpx.MockTransport(request))

    def chunk(delta, finish=None, model=goose.MODEL):
        return (
            "data: "
            + json.dumps(
                dict(model=model, choices=[dict(delta=delta, finish_reason=finish)])
            )
            + "\n\n"
        )

    raw = (
        chunk(dict(reasoning_content="ephemeral"))
        + chunk(dict(content="{}"))
        + chunk({}, "stop")
        + "data: [DONE]\n"
    )
    body = dict(
        messages=[],
        model=goose.MODEL,
        response_format=dict(type="json_schema", json_schema=dict(strict=True)),
    )
    evidence = {}
    with mock(raw) as c:
        assert (
            goose._stream(c, body, "synthetic", time.monotonic() + 3, evidence) == "{}"
        )
    assert evidence["first_delta_ms"] <= evidence[
        "first_content_ms"
    ] and "ephemeral" not in str(evidence)
    for stream, headers in [
        (raw, {"warning": "degraded"}),
        (chunk({}, model="other"), {}),
        (chunk(dict(tool_calls=[{}])), {}),
        (chunk({}, "length"), {}),
        (chunk({}), {}),
    ]:
        with mock(stream, headers) as c, pytest.raises(goose.Unavailable):
            goose._stream(c, body, "synthetic", time.monotonic() + 3, {})
    with mock(raw) as c, pytest.raises(TimeoutError):
        goose._stream(c, body, "synthetic", time.monotonic() - 1, {})
