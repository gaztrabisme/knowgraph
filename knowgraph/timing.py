"""Aggregate-only latency report: ``python3 -m knowgraph.timing < events.jsonl``.

"Cold" is the first attempted turn of a session and "warm" is every later one.
Both are ordering proxies, not observed model load state. Input holds total
durations only, so time to first token is always reported as null.
"""

import json
import math
import sys

_ERROR = "invalid input"


def _validate(row):
    """Return the four used fields, raising an error that never echoes input."""
    if isinstance(row, dict):
        session, seconds, attempts, status = (
            row.get(key) for key in ("session", "seconds", "attempts", "status")
        )
        if (
            isinstance(session, str)
            and session
            and isinstance(status, str)
            and status
            and type(attempts) is int
            and 0 <= attempts <= 3
            and type(seconds) in (int, float)
        ):
            try:
                seconds = float(seconds)
            except OverflowError:
                raise ValueError(_ERROR) from None
            if math.isfinite(seconds) and seconds >= 0:
                return session, seconds, attempts, status
    raise ValueError(_ERROR)


def _percentiles(values):
    """Count, p50 and p95 by nearest rank; percentiles are None when empty."""
    ordered = sorted(values)
    size = len(ordered)
    result = {"count": size}
    for percent in (50, 95):
        rank = (percent * size + 99) // 100  # Integer ceil, no float error.
        result[f"p{percent}_seconds"] = ordered[rank - 1] if size else None
    return result


def summarize(rows):
    """Summarize events given in append order.

    Extra keys are ignored. ``retries`` counts attempts beyond the first in
    each turn. ``verified_turns`` counts every event with status "verified".
    """
    events = no_model = retries = verified = 0
    sessions = set()
    cold, warm = [], []
    for row in rows:
        session, seconds, attempts, status = _validate(row)
        events += 1
        verified += status == "verified"
        if attempts == 0:
            no_model += 1
            continue
        retries += attempts - 1
        (warm if session in sessions else cold).append(seconds)
        sessions.add(session)
    return {
        "events": events,
        "no_model_events": no_model,
        "retries": retries,
        "verified_turns": verified,
        "attempted_turns": len(cold) + len(warm),
        "attempted_sessions": len(sessions),
        "cold": _percentiles(cold),
        "warm": _percentiles(warm),
        "ttft_seconds": None,
    }


def _reject_constant(_):
    raise ValueError(_ERROR)


def main():
    try:
        report = summarize(
            json.loads(line.decode("utf-8"), parse_constant=_reject_constant)
            for line in sys.stdin.buffer
            if line.strip()
        )
    except Exception:  # Any traceback or message could expose input.
        print(f"error: {_ERROR}", file=sys.stderr)
        return 1
    print(json.dumps(report, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
