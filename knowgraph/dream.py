"""Private, deterministic maintenance for reviewed study records. No model or shell."""

from __future__ import annotations

import argparse
import collections
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
import plistlib
import sys
from pathlib import Path
import subprocess
import re
from tempfile import TemporaryDirectory
import uuid

from .partner import gate_a, home_dir, simplified, validated


def _memory(root):
    from .memory import Memory

    return Memory(root)


def _read(pid, *, collection):
    from .retrieval import read_chunk

    return read_chunk(pid, collection=collection)


def _git(cwd, *args, raw=False):
    env = {
        "PATH": "/usr/bin:/bin",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": "",
        "LC_ALL": "C",
        "GIT_CEILING_DIRECTORIES": str(cwd.parent),
    }
    data = subprocess.run(
        [
            "/usr/bin/git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "commit.gpgSign=false",
            "-c",
            "user.name=Local study",
            "-c",
            "user.email=study@localhost",
            *args,
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        check=True,
        timeout=30,
    ).stdout
    return data if raw else data.decode().strip()


def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _safe_write(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.resolve() != path or (path.exists() and not path.is_file()):
        raise ValueError("Unsafe Dream file")
    temp = path.parent / (".draft-" + uuid.uuid4().hex)
    with temp.open("x", encoding="utf-8") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)


@contextlib.contextmanager
def _exclusive(root):
    root = Path(root).absolute()
    if root.is_symlink() or root.resolve() != root:
        raise ValueError("Choose a private physical directory")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(
        os.open(root / ".dream.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600),
        "w",
    ) as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield root


def _state(root):
    state = root / "state"
    if state.is_symlink():
        raise ValueError("Unsafe state directory")
    if not state.exists():
        with TemporaryDirectory(dir=root) as temporary:
            draft = Path(temporary) / "state"
            draft.mkdir(mode=0o700)
            _git(draft, "init", "--template=", "-b", "main")
            _git(draft, "commit", "--allow-empty", "-m", "Begin private study record")
            config = (draft / ".git/config").read_text()
            _safe_write(draft / ".git/knowgraph-dream", _hash(config))
            draft.rename(state)
    git = state / ".git"
    if not git.is_dir() or git.is_symlink():
        raise ValueError("Refusing unmanaged state")
    mark = git / "knowgraph-dream"
    if (
        not mark.is_file()
        or mark.is_symlink()
        or (git / "config").is_symlink()
        or mark.read_text() != _hash((git / "config").read_text())
    ):
        raise ValueError("Refusing unmanaged or changed repository settings")
    if _git(state, "branch", "--show-current") != "main" or _git(
        state, "status", "--porcelain", "--untracked-files=all"
    ):
        raise ValueError("Private state has pending edits")
    return state


def _publish(root, files, mode):
    """Publish only managed paths after byte-for-byte readback in an isolated worktree."""
    state = _state(root)
    for key in files:
        allowed = (
            (
                key in ("wiki/INDEX.md", "wiki/records.jsonl")
                or re.fullmatch(r"wiki/concepts/[a-f0-9]{64}\.md", key)
            )
            if mode == "wiki"
            else mode == "approval" and key in _DEST.values()
        )
        if not allowed or (state / key).resolve() != state / key:
            raise ValueError("Mixed or unexpected Dream change")
    preview = {
        k: v
        for k, v in files.items()
        if not (state / k).is_file() or (state / k).read_bytes() != v.encode()
    }
    if not preview:
        return _git(state, "rev-parse", "HEAD")
    base = _git(state, "rev-parse", "HEAD")
    branch = (
        "dream/"
        + datetime.now(timezone.utc).date().isoformat()
        + "-"
        + uuid.uuid4().hex[:12]
    )
    prefix = "wiki/" if mode == "wiki" else "harness/"
    if not all(
        key.startswith(prefix)
        and not Path(key).is_absolute()
        and ".." not in Path(key).parts
        for key in preview
    ):
        raise ValueError("Mixed or unexpected Dream change")
    with TemporaryDirectory(dir=root) as temp:
        draft = Path(temp) / "branch"
        _git(state, "worktree", "add", "-b", branch, str(draft), base)
        try:
            for key, text in preview.items():
                _safe_write(draft / key, text)
            _git(draft, "add", "--", *sorted(preview))
            if set(_git(draft, "diff", "--cached", "--name-only").splitlines()) != set(
                preview
            ):
                raise ValueError("Unexpected staged paths")
            for key, text in preview.items():
                if _git(draft, "show", ":" + key, raw=True) != text.encode():
                    raise ValueError("Staged text changed")
            _git(
                draft,
                "commit",
                "-m",
                "Verified study links"
                if mode == "wiki"
                else "Reader-approved guidance",
            )
            if _git(state, "rev-parse", "HEAD") != base or _git(
                state, "status", "--porcelain"
            ):
                raise ValueError("Concurrent private edits")
            _git(state, "merge", "--ff-only", branch)
            return _git(state, "rev-parse", "HEAD")
        finally:
            _git(state, "worktree", "remove", "--force", str(draft))


def _event_id(e):
    return str(e.get("id") or e.get("event_id") or "")


def _verified(events, read):
    """Only references to the current immutable edition survive. Never promote assistant text."""
    rows = []
    misses = 0
    seen = set()
    for e in events:
        key = _event_id(e)
        if not key or key in seen:
            raise ValueError("Missing or duplicate event ID")
        seen.add(key)
        user = e.get("user", "")
        pids = e.get("passage_ids") or []
        if (
            not isinstance(pids, list)
            or not pids
            or not validated(user)
            or user.rstrip().endswith(("?", "？"))
        ):
            misses += 1
            continue
        cards = []
        for pid in dict.fromkeys(pids):
            if not isinstance(pid, str):
                break
            src = read(pid, collection="study_partner")
            card = gate_a(src, read)
            if not card or card["passage_id"] != pid:
                break
            cards.append(card)
        if len(cards) != len(set(pids)) or not cards:
            misses += 1
            continue
        stamp = e.get("recorded_at") or e.get("created_at") or e.get("timestamp")
        date = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).isoformat()
        # Keying by concrete passage avoids conflating similar labels or translations.
        rows.append(
            {
                "event_id": key,
                "session": str(e.get("session_id", "")),
                "concept": cards[0]["passage_id"],
                "note": user,
                "valid_from": e.get("valid_from") or date,
                "recorded_at": date,
                "links": [
                    [c["passage_id"], c["source_sha256"], _hash(c["text"])]
                    for c in cards
                ],
            }
        )
    return rows, misses


def _wiki(rows):
    pages = {}
    sections = collections.defaultdict(list)
    index = [
        "# Private study notes",
        "",
        "Personal reflections. Links identify source passages only.",
        "",
    ]
    for row in rows:
        sections[row["concept"]].append(row)
    for concept, notes in sorted(sections.items()):
        name = "concepts/" + _hash(concept) + ".md"
        index.append(f"- [{concept}]({name}) · {len(notes)}")
        lines = ["# " + concept, "", "## Evolution log", ""]
        for r in notes:
            # Render the reader's own words as indented literal text.
            lines.extend(
                [
                    "### " + r["recorded_at"],
                    "",
                    *(f"    {s}" for s in r["note"].splitlines()),
                    "",
                    "Passage IDs " + " / ".join(p[0] for p in r["links"]),
                    "",
                ]
            )
        pages["wiki/" + name] = "\n".join(lines) + "\n"
    pages["wiki/INDEX.md"] = "\n".join(index) + "\n"
    pages["wiki/records.jsonl"] = "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows
    )
    return pages


def _sync(root, state):
    """Reconstruct from the committed snapshot. A failed build never replaces the last database."""
    import duckdb

    source = (state / "wiki/records.jsonl").read_text()
    database = root / "study.duckdb"
    stamp = root / ".dream-synced"
    if database.is_symlink() or stamp.is_symlink():
        raise ValueError("Unsafe study cache")
    if database.is_file() and stamp.is_file() and stamp.read_text() == _hash(source):
        return
    with TemporaryDirectory(dir=root) as temp:
        draft = Path(temp) / "study.duckdb"
        with duckdb.connect(
            str(draft), config={"threads": 1, "enable_external_access": False}
        ) as db:
            db.execute("BEGIN")
            db.execute(
                "CREATE TABLE understanding_states (event_id VARCHAR PRIMARY KEY, concept VARCHAR, note VARCHAR, valid_from TIMESTAMPTZ, recorded_at TIMESTAMPTZ)"
            )
            db.execute(
                "CREATE TABLE reflection_links (event_id VARCHAR, passage_id VARCHAR, source_sha256 VARCHAR, passage_sha256 VARCHAR, PRIMARY KEY(event_id, passage_id))"
            )
            for line in source.splitlines():
                r = json.loads(line)
                db.execute(
                    "INSERT INTO understanding_states VALUES (?,?,?,?,?)",
                    [
                        r[k]
                        for k in (
                            "event_id",
                            "concept",
                            "note",
                            "valid_from",
                            "recorded_at",
                        )
                    ],
                )
                db.executemany(
                    "INSERT INTO reflection_links VALUES (?,?,?,?)",
                    [[r["event_id"], *link] for link in r["links"]],
                )
            db.execute("COMMIT")
        draft.chmod(0o600)
        draft.replace(database)
        _safe_write(stamp, _hash(source))


# Explicitly bounded data. No proposal is executable or generated from free-form notes.
_TIPS = {
    "partner-memory": "When two reflections differ, ask whether their contexts differ before combining them.",
    "prompt": "If a question has no verified passage, request one more source clue.",
    "skill": "On returning to a passage, offer its earlier dated reflections separately from the source.",
}
_DEST = {
    "partner-memory": "harness/partner-memory.md",
    "prompt": "harness/prompts/retrieval.md",
    "skill": "harness/skills/recall.md",
}


def _suggestions(rows, events):
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r["concept"]].append(r)
    hints = {}
    # Differences are candidates for review, never inferred contradictions or doctrine.
    if any(len({r["note"] for r in g}) > 1 for g in groups.values()):
        hints["partner-memory"] = _TIPS["partner-memory"]
    if any(not e.get("passage_ids") for e in events):
        hints["prompt"] = _TIPS["prompt"]
    # Repeated views alone do not signal the reader wants the old note.
    wants_recall = re.compile(
        r"\b(?:show|recall|bring up|remind me of) (?:my |the )?(?:earlier|previous|prior) (?:notes?|reflections?)\b|nhắc lại ghi chú trước|回顾之前的笔记",
        re.I,
    )
    contrary = re.compile(
        r"\b(?:no|never|avoid|not|don.t|stop)\b.{0,30}(?:notes?|reflections?|recall)|đừng nhắc|không nhắc|不要回顾",
        re.I,
    )
    if not any(contrary.search(e.get("user", "")) for e in events) and any(
        len(
            {
                r["session"]
                for r in group
                if r["session"] and wants_recall.search(r["note"])
            }
        )
        >= 3
        for group in groups.values()
    ):
        hints["skill"] = _TIPS["skill"]
    return hints


def _approved_text(path, tip):
    if path.resolve() != path:
        raise ValueError("Unsafe guidance path")
    current = path.read_text() if path.exists() else ""
    if tip in current.splitlines():
        return current
    text = current.rstrip() + "\n" + tip + "\n" if current.strip() else tip + "\n"
    if (
        len(text.splitlines()) > 149
        or len(text.encode()) > 8192
        or not simplified(text)
    ):
        raise ValueError("Guidance exceeds approved limits")
    return text


def _checked_rows(mem, read):
    events = mem.events()
    rows, held = _verified(events, read)
    return events, rows, held


def _recover_approval(root, mem):
    # The fsynced intent records an explicit local approval. Repeating this after a
    # crash is safe even between the SQLite decision and private Git publication.
    marker = root / ".approved-operation.json"
    if marker.is_symlink():
        raise ValueError("Unsafe approval state")
    if not marker.exists():
        return None
    intent = json.loads(marker.read_text())
    pid, kind = intent["id"], intent["kind"]
    if kind not in _TIPS or intent["digest"] != _hash(_TIPS[kind]):
        raise ValueError("Unknown guidance approval")
    tip = _TIPS[kind]
    events, rows, _ = _checked_rows(mem, _read)
    if _suggestions(rows, events).get(kind) != tip:
        raise ValueError("Approved guidance needs a fresh evidence review")
    state = _state(root)
    path = _DEST[kind]
    text = _approved_text(state / path, tip)
    if _hash(text) != intent["target_hash"]:
        raise ValueError("Protected guidance changed during approval")
    if mem.decision(pid) is not True:
        # A journal alone never authorizes approval, even after a partial write.
        marker.unlink()
        return False
    _publish(root, {path: text}, "approval")
    marker.unlink()
    return True


def run(root: Path | None = None):
    root = Path(root) if root is not None else home_dir() / "personal"
    with _exclusive(root) as root:
        mem = _memory(root)
        _recover_approval(root, mem)
        events, rows, held = _checked_rows(mem, _read)
        state = _state(root)
        ledger = state / "wiki/records.jsonl"
        old = (
            {r["event_id"]: r for r in map(json.loads, ledger.read_text().splitlines())}
            if ledger.is_file()
            else {}
        )
        current = {r["event_id"]: r for r in rows}
        if any(current.get(k) != v for k, v in old.items()):
            raise ValueError(
                "Prior evidence changed or vanished. Review privately before continuing."
            )
        pages = _wiki(rows)
        _publish(root, pages, "wiki")
        _sync(root, state)
        mem.consolidate(verified_ids=set(current))
        proposed = 0
        for kind, tip in _suggestions(rows, events).items():
            # The queue owns decision history. A receipt suppresses recreation after rejection.
            marker = root / (".proposed-" + _hash(kind + tip))
            if marker.exists():
                continue
            if not any(p["kind"] == kind and p["diff"] == tip for p in mem.proposals()):
                mem.propose(kind, tip)
                proposed += 1
            _safe_write(marker, "queued")
        result = {
            "verified": len(rows),
            "added": len(rows) - len(old),
            "held": held,
            "proposed": proposed,
            "open_questions": len(mem.questions()),
        }
        from .regression import review

        product = review(mem, root)
        if product:
            result["private_replay"] = product
        _safe_write(root / "dream-status.json", json.dumps(result, sort_keys=True))
        return result


def decide(root: Path, proposal_id: str, approve: bool) -> bool:
    if type(approve) is not bool:
        return False
    with _exclusive(root) as root:
        mem = _memory(root)
        _recover_approval(root, mem)
        proposal = next((p for p in mem.proposals() if p["id"] == proposal_id), None)
        if not proposal:
            return False
        kind, tip = proposal["kind"], proposal["diff"]
        if kind not in _DEST or tip != _TIPS[kind]:
            return False
        if not approve:
            return bool(mem.decide(proposal_id, False))
        events, rows, _ = _checked_rows(mem, _read)
        if _suggestions(rows, events).get(kind) != tip:
            return False
        state = _state(root)
        path = _DEST[kind]
        text = _approved_text(state / path, tip)
        _safe_write(
            root / ".approved-operation.json",
            json.dumps(
                {
                    "id": proposal_id,
                    "kind": kind,
                    "digest": _hash(tip),
                    "target_hash": _hash(text),
                }
            ),
        )
        if mem.decide(proposal_id, True) is not True:
            (root / ".approved-operation.json").unlink()
            return False
        return _recover_approval(root, mem) is True


def launch_agent():
    """Return an opt-in LaunchAgent definition. Never install or load it."""
    env = {
        "KNOWGRAPH_HOME": str(home_dir()),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
    }
    override = os.environ.get("KNOWGRAPH_INDEX_DIR")
    if override:
        env["KNOWGRAPH_INDEX_DIR"] = str(Path(override).expanduser().resolve())
    return plistlib.dumps(
        {
            "Label": "local.knowgraph.dream",
            "ProgramArguments": [
                str(Path(sys.executable).absolute()),
                "-B",
                "-E",
                "-s",
                "-m",
                "knowgraph.dream",
                "--scheduled",
            ],
            "WorkingDirectory": str(Path(__file__).resolve().parents[1]),
            "StartCalendarInterval": {"Hour": 3, "Minute": 0},
            "EnvironmentVariables": env,
            "ProcessType": "Background",
            "Umask": 0o077,
        }
    )


def _status(*args):
    return subprocess.run(
        args,
        check=True,
        capture_output=True,
        timeout=5,
        text=True,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
    ).stdout


def idle_window():
    """Only the nightly slot, AC power, and 15+ minutes without input qualify."""
    if datetime.now().astimezone().hour != 3:
        return False
    try:
        power = _status("/usr/bin/pmset", "-g", "batt").splitlines()
        if (
            sum("Now drawing from" in line for line in power) != 1
            or power[0].strip() != "Now drawing from 'AC Power'"
        ):
            return False
        hid = _status("/usr/sbin/ioreg", "-r", "-c", "IOHIDSystem", "-d", "1")
        if hid.count('"HIDIdleTime"') != 1:
            return False
        samples = re.findall(
            r'(?m)^[^"\n]*"HIDIdleTime"\s*=\s*([0-9]{1,20})[ \t]*$', hid
        )
        return len(samples) == 1 and 900_000_000_000 <= int(samples[0]) < 2**63
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--launch-agent", action="store_true", help="Print an opt-in launchd plist only"
    )
    mode.add_argument(
        "--scheduled",
        action="store_true",
        help="Run only at 03:00–03:59 local while idle on AC",
    )
    args = parser.parse_args()
    if args.launch_agent:
        sys.stdout.buffer.write(launch_agent())
        return
    if args.scheduled and not idle_window():
        print(json.dumps({"skipped": "outside idle AC window"}))
        return
    os.umask(0o077)
    try:
        print(json.dumps(run(), sort_keys=True))
    except Exception:
        raise SystemExit(
            "Dream could not finish. Inspect local storage and retry consolidation."
        ) from None


if __name__ == "__main__":
    main()
