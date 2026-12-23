"""Paired before/after comparison using a cluster (family) bootstrap."""

import math
import random

__all__ = ["paired_delta"]


def paired_delta(
    before: dict[str, float],
    after: dict[str, float],
    groups: dict[str, str],
    *,
    seed: int = 42,
    draws: int = 2000,
) -> dict:
    """Return the mean per-case change (after - before) with a 95% interval.

    The interval is a percentile bootstrap that resamples whole families with
    replacement, keeping every case of each sampled family, so related cases
    are not treated as independent evidence. ``low`` and ``high`` are None when
    there are fewer than two families.

    Raises ValueError on invalid input; messages never include input content.
    """
    _validate(before, after, groups, seed, draws)

    differences: dict[str, list[float]] = {}
    wins = ties = losses = 0
    for case, old in before.items():
        new = after[case]
        differences.setdefault(groups[case], []).append(new - old)
        wins += new > old
        ties += new == old
        losses += new < old

    # Sorting by family and using fsum makes results independent of input order.
    families = [differences[name] for name in sorted(differences)]
    totals = [(math.fsum(values), len(values)) for values in families]
    delta = math.fsum(d for values in families for d in values) / len(before)

    low = high = None
    if len(totals) >= 2:
        rng = random.Random(seed)
        means = []
        for _ in range(draws):
            sample = rng.choices(totals, k=len(totals))
            sums, sizes = zip(*sample)
            means.append(math.fsum(sums) / sum(sizes))
        means.sort()
        low = _percentile(means, 0.025)
        high = _percentile(means, 0.975)

    return {
        "delta": delta,
        "low": low,
        "high": high,
        "cases": len(before),
        "groups": len(totals),
        "wins": wins,
        "ties": ties,
        "losses": losses,
    }


def _validate(before, after, groups, seed, draws) -> None:
    """Reject malformed input with fixed messages that echo none of it."""
    if not all(isinstance(value, dict) for value in (before, after, groups)):
        raise ValueError("before, after and groups must be dicts")
    if not before or not before.keys() == after.keys() == groups.keys():
        raise ValueError("before, after and groups need identical, nonempty keys")
    if not all(_is_label(case) for case in before):
        raise ValueError("case IDs must be nonblank strings")
    if not all(_is_label(family) for family in groups.values()):
        raise ValueError("families must be nonblank strings")
    for scores in (before, after):
        if not all(_is_score(score) for score in scores.values()):
            raise ValueError("scores must be finite numbers in [0, 1]")
    if not _is_int(seed):
        raise ValueError("seed must be an int")
    if not _is_int(draws) or not 100 <= draws <= 50_000:
        raise ValueError("draws must be an int from 100 to 50000")


def _is_label(value) -> bool:
    """True for a string with at least one non-whitespace character."""
    return isinstance(value, str) and bool(value.strip())


def _is_int(value) -> bool:
    """True for an int that is not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_score(value) -> bool:
    """True for a non-bool int or float in [0, 1]; NaN and infinity fail."""
    return (_is_int(value) or isinstance(value, float)) and 0 <= value <= 1


def _percentile(ordered: list[float], fraction: float) -> float:
    """Linearly interpolated percentile of an ascending, nonempty list."""
    position = fraction * (len(ordered) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight
