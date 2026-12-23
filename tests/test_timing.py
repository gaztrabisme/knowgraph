import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from knowgraph.timing import summarize

ROOT = Path(__file__).resolve().parents[1]
SECRET = "SECRET-do-not-leak"
EMPTY = {"count": 0, "p50_seconds": None, "p95_seconds": None}


def row(session="a", seconds=1.0, attempts=1, status="verified", **extra):
    return dict(
        session=session, seconds=seconds, attempts=attempts, status=status, **extra
    )


def run_cli(data):
    return subprocess.run(
        [sys.executable, "-m", "knowgraph.timing"],
        input=data,
        cwd=ROOT,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        timeout=30,
    )


class SummarizeTests(unittest.TestCase):
    def test_mixed_sessions(self):
        rows = [
            row("a", 99, 0, "skipped"),  # Must not consume the cold slot.
            row("a", 10, 1),
            row("b", 30, 3, "failed"),
            row("a", 2, 2),
            row("b", 4, 1, "Verified"),
            row("a", 6, 1, "failed"),
            row("c", 77, 0),  # No attempts, so not an attempted session.
        ]
        self.assertEqual(
            summarize(iter(rows)),
            {
                "events": 7,
                "no_model_events": 2,
                "retries": 3,
                "verified_turns": 3,
                "attempted_turns": 5,
                "attempted_sessions": 2,
                "cold": {"count": 2, "p50_seconds": 10.0, "p95_seconds": 30.0},
                "warm": {"count": 3, "p50_seconds": 4.0, "p95_seconds": 6.0},
                "ttft_seconds": None,
            },
        )

    def test_nearest_rank(self):
        for size, p50, p95 in ((1, 1, 1), (20, 10, 19), (21, 11, 20), (100, 50, 95)):
            with self.subTest(size=size):
                rows = [row(str(i), i) for i in range(size, 0, -1)]
                self.assertEqual(
                    summarize(rows)["cold"],
                    {"count": size, "p50_seconds": p50, "p95_seconds": p95},
                )

    def test_empty(self):
        report = summarize([])
        self.assertEqual(report["events"], 0)
        self.assertEqual(report["cold"], EMPTY)
        self.assertEqual(report["warm"], EMPTY)
        self.assertIsNone(report["ttft_seconds"])

    def test_invalid_rows(self):
        bad = {
            "session": ("", None, 1),
            "seconds": (
                -1,
                float("nan"),
                float("inf"),
                float("-inf"),
                10**400,
                True,
                "1",
                None,
            ),
            "attempts": (-1, 4, 1.0, True, "1", None),
            "status": ("", None, 1),
        }
        rows = [None, [], SECRET]
        for key, values in bad.items():
            base = row(SECRET, status=SECRET)
            rows.append({k: v for k, v in base.items() if k != key})
            rows.extend({**base, key: value} for value in values)
        for index, item in enumerate(rows):
            with self.subTest(index=index):
                with self.assertRaises(ValueError) as caught:
                    summarize([item])
                self.assertEqual(str(caught.exception), "invalid input")

    def test_no_leaks(self):
        report = summarize(
            [row(SECRET + "-id", status=SECRET, note=SECRET, **{SECRET: SECRET})]
        )
        self.assertNotIn(SECRET, json.dumps(report))


class CliTests(unittest.TestCase):
    def test_report(self):
        rows = [row(SECRET, 2, status=SECRET, note=SECRET), row(SECRET, 3)]
        data = "\n".join(map(json.dumps, rows)) + "\n\n"
        result = run_cli(data.encode())
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(json.loads(result.stdout), summarize(rows))
        self.assertNotIn(SECRET.encode(), result.stdout)

    def test_empty(self):
        result = run_cli(b"")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), summarize([]))

    def test_malformed_input_is_sanitized(self):
        good = json.dumps(row(SECRET)).encode() + b"\n"
        cases = [
            SECRET.encode(),
            b'{"session": "' + SECRET.encode(),
            b"\xff" + SECRET.encode(),
            json.dumps([SECRET]).encode(),
            json.dumps(row(SECRET, float("nan"))).encode(),
            json.dumps(row(SECRET, note=float("inf"))).encode(),
            json.dumps(row(SECRET)).replace("1.0", "1e999").encode(),
            b"[" * 100_000,
        ]
        for index, case in enumerate(cases):
            with self.subTest(index=index):
                result = run_cli(good + case + b"\n")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(result.stderr.strip(), b"error: invalid input")


if __name__ == "__main__":
    unittest.main()
