"""Temporary private notebooks, no live sessions or external provider."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import UUID

import duckdb
import pytest

from knowgraph import dream
from knowgraph.memory import Memory
from knowgraph.partner import Partner


def test_collision_replay_and_private_storage(tmp_path):
    root = tmp_path / "personal"
    mem = Memory(root)
    assert root.stat().st_mode & 0o777 == 0o700
    assert mem.path.stat().st_mode & 0o777 == 0o600
    first = mem.record("s", "Mưa mùa xuân?", "Question", ["p"])
    assert str(UUID(first)) == first
    assert datetime.fromisoformat(mem.events()[0]["recorded_at"]).tzinfo == timezone.utc
    mem.record("s", " MƯA mùa xuân？", "Question", ["p"])
    assert mem.consolidate()["opened"] == 1
    (q,) = mem.questions("mưa")
    assert not mem.questions("lạ")
    with pytest.raises(ValueError):
        mem.record("s", "Reply", "Ok", [], "missing")
    for session in ("a", "b"):
        mem.record(session, "Reply " + session, "Ok", ["p"], q["id"])
    assert len(mem.questions()) == 1
    assert mem.consolidate() == {"added": 2, "opened": 0, "resolved": 1}
    mem = Memory(root)
    assert [r["note"] for r in mem.history("p")] == ["Reply a", "Reply b"]
    assert len(mem.events()) == 4
    assert mem.consolidate() == {"added": 0, "opened": 0, "resolved": 0}
    mem.record("s", "Mưa mùa xuân?", "Question", ["p"])
    assert mem.consolidate()["opened"] == 0 and not mem.questions()
    with pytest.raises(ValueError):
        mem.record("s", "late", "Ok", [], q["id"])


def test_decisions_atomic_and_strict(tmp_path):
    mem = Memory(tmp_path / "personal")
    pid = mem.propose("prompt", "Try a different question.")
    assert mem.decision(pid) is None
    for x in (1, "false", None):
        assert not mem.decide(pid, x)
    assert len(mem.proposals()) == 1
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda flag: mem.decide(pid, flag), [False, True]))
    assert sum(results) == 1 and mem.decision(pid) is results[1]
    assert not mem.decide(pid, True)
    assert mem.propose("prompt", "Try a different question.") == pid
    assert not mem.proposals()
    assert mem.decision("no") is None


def test_history_keeps_corrections_and_holds_stale(tmp_path):
    mem = Memory(tmp_path / "personal")
    first = mem.record("a", "First", "Ok", ["p"])
    second = mem.record(
        "b", "Corrected", "Ok", ["p"], valid_from="2026-11-01T00:00:00Z"
    )
    mem.record("c", "Unknown", "Ok", ["missing"])
    mem.consolidate(verified_ids={first, second})
    rows = mem.history("p")
    assert len(rows) == 2 and rows[1]["valid_from"].startswith("2026-11-01")
    assert len(mem.history()) == 2 and len(mem.events()) == 3
    mem.consolidate(verified_ids={second})
    assert [r["note"] for r in mem.history()] == ["Corrected"]


def test_symlink_rejected(tmp_path):
    root = tmp_path / "personal"
    root.mkdir()
    (root / "memory.sqlite").symlink_to(tmp_path / "other")
    with pytest.raises(ValueError):
        Memory(root)
    assert not (tmp_path / "other").exists()


class Fixture:
    def read_chunk(self, pid, *, collection):
        if pid != "p":
            return None
        return dict(
            collection=collection,
            passage_id="p",
            work_id="book",
            chapter_id="section",
            lang="zh-Hans",
            edition="1",
            text="春雨。",
            source_sha256="c" * 64,
            start_offset=0,
            end_offset=3,
        )

    def search(self, query, *, language, collection, **kwargs):
        return (
            [self.read_chunk("p", collection=collection)]
            if language == "zh-Hans"
            else []
        )


def test_real_dream_reader_history_and_approval(tmp_path, monkeypatch):
    source = Fixture()
    monkeypatch.setattr(dream, "_read", source.read_chunk)
    home = tmp_path.resolve()
    partner = Partner(home, retrieval=source)

    def turn(msg, q=None):
        return partner.turn(msg, "en", q, passages_only=True)

    turn("How does 春雨 sound?")
    assert partner.consolidate()["open_questions"] == 1
    (q,) = partner.memory.questions("春雨")
    assert turn("春雨?")["suggestion"]["id"] == q["id"]
    turn("春雨 sounds light", q["id"])
    turn("春雨 sounds heavy", q["id"])
    result = partner.consolidate()
    assert result["added"] == 2 and result["open_questions"] == 1
    assert not any(x["id"] == q["id"] for x in partner.memory.questions())
    assert [r["note"] for r in partner.memory.history()] == [
        "春雨 sounds light",
        "春雨 sounds heavy",
    ]
    state = home / "personal/state"
    assert not (state / "harness").exists()
    pid = next(
        x["id"] for x in partner.memory.proposals() if x["kind"] == "partner-memory"
    )
    assert partner.decide(pid, True)
    assert partner.memory.decision(pid) is True
    assert (state / "harness/partner-memory.md").is_file()
    before = dream._git(state, "rev-parse", "HEAD")
    assert partner.consolidate()["added"] == 0
    assert dream._git(state, "rev-parse", "HEAD") == before
    assert not dream._git(state, "status", "--porcelain")
    with duckdb.connect(str(home / "personal/study.duckdb"), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM reflection_links").fetchone() == (2,)
