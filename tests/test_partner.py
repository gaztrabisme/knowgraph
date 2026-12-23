import json

import pytest
from fastapi.testclient import TestClient

from knowgraph import goose
from knowgraph.partner import Partner, gate_a, gate_b, _approved_notes
from knowgraph.web import create_app


def row(lang, text):
    return {
        "collection": "study_partner",
        "work_id": "w",
        "chapter_id": "c",
        "lang": lang,
        "passage_id": "w." + lang,
        "edition": "2024",
        "text": text,
        "start_offset": 21,
        "end_offset": 21 + len(text),
        "source_sha256": "e" * 64,
    }


class Retrieval:
    def __init__(self):
        self.records = {
            k: row(k, v)
            for k, v in (
                ("vi", "Cơn mưa mùa xuân."),
                ("en", "Spring rain."),
                ("zh-Hans", "春雨落在窗边。"),
            )
        }

    def search(self, query, *, language, **kwargs):
        return [self.records[language].copy()] if language in self.records else []

    def read_chunk(self, pid, *, collection):
        return next((r for r in self.records.values() if r["passage_id"] == pid), None)


class Memory:
    def __init__(self):
        self.events = []

    def record(self, *args, **kwargs):
        self.events.append((args, kwargs))

    def questions(self, query=""):
        return [{"id": "q1", "text": "Spring rain?"}]

    def proposals(self):
        return [{"id": "p1", "kind": "note", "diff": "one line"}]

    def history(self):
        return []


@pytest.fixture
def app_partner(tmp_path):
    return Partner(
        tmp_path,
        memory=Memory(),
        retrieval=Retrieval(),
        select=lambda *_: {"focus": "contrast", "first": "春雨", "second": "窗边"},
    )


@pytest.mark.parametrize(
    "field,bad",
    [
        ("edition", "other"),
        ("text", "forged"),
        ("lang", "zh-Hant"),
        ("work_id", "fake"),
        ("chapter_id", "fake"),
        ("source_sha256", "0" * 64),
        ("collection", "demo"),
        ("derived", True),
        ("passage_id", "bad"),
    ],
)
def test_reject_substitution(app_partner, field, bad):
    src = app_partner.retrieval
    assert gate_a(dict(src.records["vi"], **{field: bad}), src.read_chunk) is None


def test_reflection_and_memory(app_partner):
    seen = []

    def select(home, prompt):
        seen.append(json.loads(prompt))
        return {"focus": "context", "first": "春雨", "second": ""}

    app_partner.select = select
    r = app_partner.turn("Mưa mùa xuân")
    assert "春雨" in r["answer"] and r["answer"].count("?") == 1
    assert len(r["cards"]) == 3 and r["suggestion"]["id"] == "q1"
    assert seen[0]["pending_question"] == "Spring rain?"
    app_partner.turn("Spring rain", "en", "q1")
    assert seen[1]["prior"][0]["reader"] == "Mưa mùa xuân"
    assert app_partner.memory.events[-1][1]["clarification_id"] == "q1"
    with pytest.raises(ValueError):
        app_partner.turn("Spring rain", "en", "no")


def test_unreviewed_or_mislabeled_import_never_reaches_reader(app_partner):
    src = app_partner.retrieval
    item = src.records["en"]
    for flag in ({"review_required": True}, {"verified": False}):
        assert gate_a(dict(item, **flag), src.read_chunk) is None
    item.update(title="Spring")
    assert gate_a(dict(item, title="Wrong"), src.read_chunk)["title"] == "Spring"
    item.update(title="氣")
    assert "title" not in gate_a(item, src.read_chunk)
    for edition in ("氣", "book\x1b"):
        item.update(edition=edition)
        assert gate_a(item, src.read_chunk) is None


def test_comparison_never_crosses_sections(app_partner):
    app_partner.retrieval.records["zh-Hans"]["chapter_id"] = "other"
    r = app_partner.turn("Spring rain", "en")
    assert r["status"] == "no_chinese" and len(r["cards"]) == 2


def test_passages_only_never_contacts_goose(app_partner):
    app_partner.select = lambda *_: pytest.fail("Goose called")
    result = app_partner.turn("Spring rain", "en", passages_only=True)
    assert len(result["cards"]) == 3 and result["status"] == "passages_only"


def test_affirmative_answer_never_leaks(app_partner):
    calls = []

    def bad(*_):
        calls.append(1)
        return {
            "focus": "word",
            "first": "春雨",
            "second": "",
            "extra": "You must accept this",
        }

    app_partner.select = bad
    r = app_partner.turn("Spring rain", "en")
    assert r["retries"] == 2 and len(calls) == 3 and r["status"] == "invalid_choice"
    assert "must accept" not in str(r) + str(app_partner.memory.events)
    assert gate_b({"focus": "word", "first": "假", "second": ""}, "春雨", "vi") is None
    assert (
        gate_b({"focus": "word", "first": "春", "second": "雨"}, "春雨", "vi") is None
    )


def test_out_of_scope_and_no_traditional(app_partner):
    assert app_partner.turn("What is the capital of France?", "en")["cards"] == []
    assert app_partner.turn("Spring rain forecast", "en")["cards"] == []
    assert app_partner.turn("Spring rain 雪", "en")["cards"] == []
    with pytest.raises(ValueError):
        app_partner.turn("氣")
    app_partner.retrieval.records["zh-Hans"]["lang"] = "zh-Hant"
    assert app_partner.turn("mưa")["status"] == "no_chinese"


def test_process_socket_guard():
    import socket

    with socket.socket() as sock:
        goose._local_socket("socket.connect", (sock, ("127.0.0.1", 8000)))
        for event in ("socket.connect", "socket.bind", "socket.sendto"):
            with pytest.raises(PermissionError):
                goose._local_socket(event, (sock, ("203.0.113.1", 80)))
        with pytest.raises(PermissionError):
            goose._local_socket("socket.getaddrinfo", ("external.invalid", 443))


def test_memory_file_limits(tmp_path):
    path = tmp_path / "personal/state/harness/partner-memory.md"
    path.parent.mkdir(parents=True)
    path.write_text("Prefer Vietnamese.")
    assert _approved_notes(tmp_path) == "Prefer Vietnamese."
    for text in ("x\n" * 150, "http://example.com", "[click](other)", "x" * 8193):
        path.write_text(text)
        assert _approved_notes(tmp_path) == ""


def test_web_browser_boundary(app_partner, monkeypatch):
    events = []
    monkeypatch.setattr(app_partner, "consolidate", lambda: events.append("run"))
    monkeypatch.setattr(
        app_partner, "decide", lambda i, a: events.append((i, a)) or True
    )
    with TestClient(
        create_app(app_partner),
        base_url="http://127.0.0.1:8787",
        client=("127.0.0.1", 3000),
    ) as client:
        assert client.get("/").status_code == 200
        assert (
            client.get("/api/state", headers={"Host": "elsewhere"}).status_code == 403
        )
        token = client.get("/api/state").json()["token"]
        h = {"X-Study-Token": token, "Origin": "http://127.0.0.1:8787"}
        assert client.post("/api/turn", json={"text": "mưa"}).status_code == 403
        assert (
            client.post(
                "/api/turn",
                json={"text": "mưa"},
                headers={**h, "Origin": "http://elsewhere"},
            ).status_code
            == 403
        )
        reply = client.post("/api/turn", json={"text": "mưa"}, headers=h)
        assert reply.status_code == 200 and reply.json()["terms"] == ["春雨", "窗边"]
        assert reply.headers["cache-control"] == "no-store"
        assert client.post("/api/consolidate", json={}, headers=h).status_code == 200
        for approve in ("false", 1, 0):
            assert (
                client.post(
                    "/api/decide", json={"id": "p1", "approve": approve}, headers=h
                ).status_code
                == 422
            )
        assert (
            client.post(
                "/api/decide", json={"id": "p1", "approve": False}, headers=h
            ).status_code
            == 200
        )
        assert events == ["run", ("p1", False)]


def test_vendor_rejection_has_no_model_content(app_partner):
    def fail(*_):
        raise goose.Unavailable("private")

    app_partner.select = fail
    result = app_partner.turn("mưa")
    assert "private" not in str(result) and result["status"] == "provider_unavailable"


class ScopeRetrieval(Retrieval):
    """An intentionally unreliable backend returns both books even under a filter."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self.records.update(
            {
                "z." + lang: dict(item, work_id="zhuan-falun", passage_id="z." + lang)
                for lang, item in self.records.items()
            }
        )

    def search(self, query, *, language, work, **kwargs):
        self.calls.append((query, language, work))
        return [
            dict(item) for item in self.records.values() if item["lang"] == language
        ]


@pytest.mark.parametrize(
    ("query", "requested", "actual"),
    [
        ("Spring rain", "auto", "all"),
        ("Zhuan Falun Spring rain", "auto", "zhuan-falun"),
        ("Chuyển Pháp Luân Spring rain", "auto", "zhuan-falun"),
        ("转法轮 Spring rain", "auto", "zhuan-falun"),
        ("Spring rain", "zhuan-falun", "zhuan-falun"),
        ("Zhuan Falun Spring rain", "all", "all"),
    ],
)
def test_work_filter_rechecks_identity_without_rewriting_text(
    app_partner, query, requested, actual
):
    lookup = app_partner.retrieval = ScopeRetrieval()
    result = app_partner.turn(query, "en", work=requested, passages_only=True)
    assert result["work"] == actual and result["requested_work"] == requested
    selected = "w" if actual == "all" else actual
    assert len(result["cards"]) == 3 and {c["work_id"] for c in result["cards"]} == {
        selected
    }
    assert lookup.calls[0][2] == (None if actual == "all" else actual)
    assert all(call[0] == query for call in lookup.calls)
    assert all(call[2] == selected for call in lookup.calls[1:])
    assert app_partner.memory.events[-1][0][1] == query


def test_deleted_or_missing_scoped_hit_never_broadens(app_partner):
    assert app_partner.turn("mưa", work="zhuan-falun")["status"] == "no_evidence"
    assert app_partner.turn("mưa")["cards"]
    with pytest.raises(ValueError):
        app_partner.turn("mưa", work="../other")


def test_work_is_per_request_and_excludes_other_scopes_from_model(app_partner):
    app_partner.retrieval = ScopeRetrieval()
    prompts = []

    def select(_, payload):
        prompts.append(json.loads(payload))
        return {"focus": "word", "first": "春雨", "second": ""}

    app_partner.select = select
    with TestClient(
        create_app(app_partner),
        base_url="http://127.0.0.1:8787",
        client=("127.0.0.1", 3001),
    ) as client:
        headers = {
            "X-Study-Token": client.get("/api/state").json()["token"],
            "Origin": "http://127.0.0.1:8787",
        }

        def post(**extra):
            return client.post(
                "/api/turn",
                headers=headers,
                json={"lang": "en", "text": "Spring rain", **extra},
            )

        assert post(work="demo").status_code == 422
        assert post(work="zhuan-falun").json()["work"] == "zhuan-falun"
        second = post().json()
        assert second["work"] == "all" and second["requested_work"] == "auto"
        assert {c["work_id"] for c in second["cards"]} == {"w"}
        assert prompts[1]["prior"] == [] and prompts[1]["reader"] == "Spring rain"
