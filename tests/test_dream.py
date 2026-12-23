"""Synthetic, local-only Dream checks with throwaway repositories."""

import duckdb
import pytest

from knowgraph import dream as d


class Ledger:
    def __init__(self):
        self.records = []
        self.queue = {}
        self.decisions = {}
        self.pending = {"q1"}

    def events(self):
        return self.records

    def questions(self):
        return list(self.pending)

    def consolidate(self, verified_ids):
        self.verified_ids = verified_ids
        for r in self.records:
            if r["id"] not in verified_ids:
                continue
            self.pending.discard(r.get("clarification_id"))

    def proposals(self):
        return list(self.queue.values())

    def propose(self, kind, diff):
        self.queue[kind] = {"id": kind, "kind": kind, "diff": diff}
        return kind

    def decide(self, p, approve):
        if not self.queue.pop(p, None):
            return False
        self.decisions[p] = approve
        return True

    def decision(self, p):
        return self.decisions.get(p)

    def append(self, n, pids=("p",), **kw):
        row = dict(
            id=f"e{n}",
            session_id=f"s{n}",
            user=f"My observation {n}",
            assistant="Never publish this",
            passage_ids=list(pids),
            recorded_at="2026-12-21T10:00:00Z",
        )
        row.update(kw)
        self.records.append(row)


def read(pid, *, collection):
    if pid != "p":
        return None
    return dict(
        passage_id="p",
        collection=collection,
        lang="vi",
        work_id="alpha",
        chapter_id="one",
        source_sha256="a" * 64,
        text="primary",
        start_offset=0,
        end_offset=7,
        edition="one",
    )


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "personal"
    ledger = Ledger()
    monkeypatch.setattr(d, "_memory", lambda _: ledger)
    monkeypatch.setattr(d, "_read", read)
    # Confirm inherited Git settings and hostile hook commands cannot redirect publication.
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "wrong"))
    return root, ledger


def head(root):
    return d._git(root / "state", "rev-parse", "HEAD")


def test_merge_and_replay(fixture):
    root, ledger = fixture
    ledger.append(1, clarification_id="q1")
    ledger.append(2, clarification_id="q1")
    ledger.append(3, ("p", "missing"))
    ledger.append(4, user="Question?")
    ledger.append(5, ())
    result = d.run(root)
    assert (
        result["added"] == 2 and result["held"] == 3 and result["open_questions"] == 0
    )
    before = head(root)
    assert d.run(root)["added"] == 0 and head(root) == before
    assert ledger.verified_ids == {"e1", "e2"}
    text = (root / "state/wiki/records.jsonl").read_text()
    assert (
        "Never publish" not in text
        and "Question?" not in text
        and "missing" not in text
    )
    with duckdb.connect(str(root / "study.duckdb"), read_only=True) as db:
        assert db.execute("select count(*) from understanding_states").fetchone() == (
            2,
        )
        assert db.execute("select count(*) from reflection_links").fetchone() == (2,)
    assert not (root.parent / "wrong").exists()


def test_interrupted_rebuild_and_reject(fixture, monkeypatch):
    root, ledger = fixture
    ledger.append(1)
    ledger.append(2)
    with monkeypatch.context() as temp:

        def stop(*args):
            raise RuntimeError("interrupted")

        temp.setattr(d, "_sync", stop)
        with pytest.raises(RuntimeError, match="interrupted"):
            d.run(root)
    commit = head(root)
    assert not (root / "study.duckdb").exists()
    assert d.run(root)["verified"] == 2 and (root / "study.duckdb").exists()
    assert d.decide(root, "partner-memory", False)
    assert not d.decide(root, "partner-memory", True)
    assert d.run(root)["proposed"] == 0 and head(root) == commit
    assert not (root / "state/harness").exists()


def test_three_sessions_and_approved_only(fixture):
    root, ledger = fixture
    for i in range(1, 4):
        ledger.append(i, session_id="same", user="Show my previous notes")
    d.run(root)
    assert "skill" not in ledger.queue
    ledger.append(4, user="Show my earlier notes")
    ledger.append(5, user="Recall my prior reflections")
    d.run(root)
    assert "skill" in ledger.queue
    assert not (root / "state/harness").exists()
    assert d.decide(root, "skill", True)
    assert not d.decide(root, "skill", True)
    skill = root / "state/harness/skills/recall.md"
    assert (
        skill.read_text().strip() == d._TIPS["skill"]
        and not skill.stat().st_mode & 0o111
    )
    ledger.propose("prompt", "Untrusted proposal")
    assert not d.decide(root, "prompt", True)
    assert not (root / "state/harness/prompts").exists()
    assert d.decide(root, "partner-memory", True)


def test_refuse_dirty_and_changed_sources(fixture):
    root, ledger = fixture
    ledger.append(1)
    d.run(root)
    before = head(root)
    ledger.records[0]["passage_ids"] = ["missing"]
    with pytest.raises(ValueError, match="Prior evidence"):
        d.run(root)
    ledger.records[0]["passage_ids"] = ["p"]
    (root / "state/reader-note").write_text("preserve me")
    with pytest.raises(ValueError, match="pending edits"):
        d.run(root)
    assert head(root) == before


def test_protected_limit_and_mixed_changes(fixture):
    root, _ = fixture
    root.mkdir()
    path = root / "notes.md"
    path.write_text("line\n" * 149)
    with pytest.raises(ValueError, match="limits"):
        d._approved_text(path, "extra")
    with pytest.raises(ValueError, match="Mixed"):
        d._publish(
            root, {"wiki/note.md": "note", "harness/partner-memory.md": "extra"}, "wiki"
        )


def test_crash_after_approval_records_before_publish(fixture, monkeypatch):
    root, ledger = fixture
    ledger.append(1)
    ledger.append(2)
    d.run(root)
    before = head(root)
    with monkeypatch.context() as temp:

        def stop(*args):
            raise RuntimeError("power loss")

        temp.setattr(d, "_publish", stop)
        with pytest.raises(RuntimeError, match="power loss"):
            d.decide(root, "partner-memory", True)
    assert "partner-memory" not in ledger.queue
    assert head(root) == before
    assert not (root / "state/harness/partner-memory.md").exists()
    d.run(root)
    applied = head(root)
    assert applied != before
    assert (root / "state/harness/partner-memory.md").read_text().count(
        d._TIPS["partner-memory"]
    ) == 1
    d.run(root)
    assert head(root) == applied


def test_exact_staged_readback_rejects_missing_newline(fixture, monkeypatch):
    root, ledger = fixture
    ledger.append(1)
    original = d._git

    def altered(cwd, *args, **kwargs):
        result = original(cwd, *args, **kwargs)
        if args[0] == "show" and kwargs.get("raw"):
            return result.rstrip()
        return result

    monkeypatch.setattr(d, "_git", altered)
    with pytest.raises(ValueError, match="Staged text changed"):
        d.run(root)
    assert not (root / "state/wiki").exists()


def test_unconfirmed_or_contradicted_recall(fixture):
    _, ledger = fixture
    for i in range(4):
        ledger.append(i)
    rows, _ = d._verified(ledger.events(), read)
    assert "skill" not in d._suggestions(rows, ledger.events())
    for i in range(4, 7):
        ledger.append(i, user="Show my previous notes")
    rows, _ = d._verified(ledger.events(), read)
    assert "skill" in d._suggestions(rows, ledger.events())
    ledger.append(7, user="Do not show my previous notes")
    assert "skill" not in d._suggestions(rows, ledger.events())


def test_interruption_before_decision_requires_fresh_approval(fixture, monkeypatch):
    root, ledger = fixture
    ledger.append(1)
    ledger.append(2)
    d.run(root)
    with monkeypatch.context() as patch:

        def interrupt(*args):
            raise RuntimeError("lost power")

        patch.setattr(ledger, "decide", interrupt)
        with pytest.raises(RuntimeError):
            d.decide(root, "partner-memory", True)
    d.run(root)
    assert "partner-memory" in ledger.queue
    assert not (root / "state/harness/partner-memory.md").exists()


def test_launch_agent_template(monkeypatch, tmp_path):
    import plistlib
    import sys

    monkeypatch.setenv("KNOWGRAPH_HOME", str(tmp_path / "no-write"))
    monkeypatch.setattr(
        d.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected service call")
    )
    monkeypatch.setenv("KNOWGRAPH_INDEX_DIR", str(tmp_path / "verified"))
    cfg = plistlib.loads(d.launch_agent())
    assert cfg["EnvironmentVariables"]["KNOWGRAPH_INDEX_DIR"] == str(
        (tmp_path / "verified").resolve()
    )
    assert cfg["StartCalendarInterval"] == {"Hour": 3, "Minute": 0}
    assert cfg["ProgramArguments"] == [
        sys.executable,
        "-B",
        "-E",
        "-s",
        "-m",
        "knowgraph.dream",
        "--scheduled",
    ]
    assert cfg["EnvironmentVariables"]["KNOWGRAPH_HOME"] == str(
        (tmp_path / "no-write").resolve()
    )
    assert not (tmp_path / "no-write").exists()
    assert not cfg.get("RunAtLoad") and not cfg.get("KeepAlive")


@pytest.mark.parametrize(
    ("hour", "source", "sample", "allowed"),
    [
        (3, "AC Power", '"HIDIdleTime" = 900000000000', True),
        (3, "AC Power", '"HIDIdleTime" = 899999999999', False),
        (3, "Battery Power", '"HIDIdleTime" = 900000000000', False),
        (3, "AC Power", '"HIDIdleTime" = 900000000000\n"HIDIdleTime" = 0', False),
        (3, "AC Power", '"HIDIdleTime" = 99999999999999999999', False),
        (3, "AC Power", "missing", False),
        (3, "AC Power", None, False),
        (8, "AC Power", '"HIDIdleTime" = 900000000000', False),
    ],
)
def test_idle_guard(monkeypatch, hour, source, sample, allowed):
    from unittest.mock import Mock

    clock = Mock()
    clock.now.return_value.astimezone.return_value.hour = hour
    monkeypatch.setattr(d, "datetime", clock)

    def status(*args):
        assert hour == 3
        if not sample:
            raise d.subprocess.TimeoutExpired("private", 5)
        if args == ("/usr/bin/pmset", "-g", "batt"):
            return f"Now drawing from '{source}'"
        assert args == ("/usr/sbin/ioreg", "-r", "-c", "IOHIDSystem", "-d", "1")
        return sample

    monkeypatch.setattr(d, "_status", status)
    assert d.idle_window() is allowed


def test_guard_refuses_before_accessing_ledger(monkeypatch):
    import sys

    monkeypatch.setattr(sys, "argv", ["dream", "--scheduled"])
    monkeypatch.setattr(d, "idle_window", lambda: False)
    monkeypatch.setattr(d, "run", lambda: pytest.fail("unexpected Dream run"))
    d.main()


def test_real_memory_history_excludes_held_entries(monkeypatch, tmp_path):
    from knowgraph.memory import Memory

    root = tmp_path.resolve() / "personal"
    mem = Memory(root)
    monkeypatch.setattr(d, "_read", read)
    mem.record("s0", "My question?", "reply", ["p"])
    mem.record("s0", "Unresolved claim", "reply", ["p", "missing"])
    good = mem.record("s1", "A first note", "reply", ["p"])
    assert d.run(root)["verified"] == 1
    assert [x["event_id"] for x in mem.history()] == [good]
    q = mem.questions()[0]["id"]
    for n in (2, 3):
        mem.record(f"s{n}", f"Another note {n}", "reply", ["p"], q)
    assert d.run(root)["verified"] == 3
    assert not mem.questions() and len(mem.history()) == 3
    pid = next(p["id"] for p in mem.proposals() if p["kind"] == "partner-memory")
    assert d.decide(root, pid, True) and mem.decision(pid) is True


def test_conflicting_machine_samples_denied(monkeypatch):
    from unittest.mock import Mock

    clock = Mock()
    clock.now.return_value.astimezone.return_value.hour = 3
    monkeypatch.setattr(d, "datetime", clock)
    ac = "Now drawing from 'AC Power'"
    hid = '"HIDIdleTime" = 900000000000'
    for pair in [
        (ac + "\nNow drawing from 'Battery Power'", hid),
        (ac, hid + '\n"HIDIdleTime" = ???'),
    ]:
        monkeypatch.setattr(d, "_status", Mock(side_effect=pair))
        assert not d.idle_window()
