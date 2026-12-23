"""Synthetic tests for knowgraph.paired."""

import math
import random
import unittest

from knowgraph.paired import paired_delta


def build(families):
    """Turn {family: [(before, after), ...]} into the three input dicts."""
    before, after, groups = {}, {}, {}
    for family, pairs in families.items():
        for index, (old, new) in enumerate(pairs):
            case = f"{family}-{index}"
            before[case], after[case], groups[case] = old, new, family
    return before, after, groups


class PairedDeltaTests(unittest.TestCase):
    def test_uneven_clusters_are_weighted_per_case(self):
        data = build({"big": [(0.25, 0.75)] * 9, "small": [(0.75, 0.25)]})
        result = paired_delta(*data)
        # Per-case mean, not the mean of family means (which would be 0).
        self.assertAlmostEqual(result["delta"], 0.4)
        # Each single-family resample has probability 1/4, beyond the tails.
        self.assertEqual((result["low"], result["high"]), (-0.5, 0.5))
        self.assertEqual((result["cases"], result["groups"]), (10, 2))
        self.assertEqual((result["wins"], result["ties"], result["losses"]), (9, 0, 1))

    def test_whole_families_are_resampled(self):
        mixed = [(0.0, 1.0), (1.0, 0.0)]
        result = paired_delta(*build({"a": mixed, "b": mixed, "c": mixed}))
        # Resampling single cases would give a wide interval here.
        self.assertEqual((result["delta"], result["low"], result["high"]), (0, 0, 0))
        self.assertEqual((result["wins"], result["losses"]), (3, 3))

    def test_single_group_has_no_interval(self):
        for pairs in ([(0, 1)], [(0.0, 1.0), (0.5, 0.5), (1.0, 0.5)]):
            with self.subTest(size=len(pairs)):
                result = paired_delta(*build({"only": pairs}))
                self.assertIsNone(result["low"])
                self.assertIsNone(result["high"])
                self.assertEqual(result["groups"], 1)
                self.assertEqual(result["cases"], len(pairs))

    def test_all_ties_collapse_to_zero(self):
        result = paired_delta(*build({"a": [(0.2, 0.2)] * 3, "b": [(1, 1.0)]}))
        self.assertEqual(
            result,
            {
                "delta": 0,
                "low": 0,
                "high": 0,
                "cases": 4,
                "groups": 2,
                "wins": 0,
                "ties": 4,
                "losses": 0,
            },
        )

    def test_input_order_does_not_change_result(self):
        rng = random.Random(7)
        data = build(
            {
                f"f{n}": [(rng.random(), rng.random()) for _ in range(n)]
                for n in range(1, 8)
            }
        )
        order = list(data[0])
        expected = paired_delta(*data)
        for _ in range(3):
            shuffled = []
            for mapping in data:
                rng.shuffle(order)
                shuffled.append({case: mapping[case] for case in order})
            self.assertEqual(paired_delta(*shuffled), expected)
        self.assertLess(expected["low"], expected["high"])

    def test_seed_and_draws_bounds(self):
        data = build({"a": [(0, 1)], "b": [(1, 0)]})
        for draws in (100, 50_000):
            result = paired_delta(*data, seed=0, draws=draws)
            self.assertEqual((result["low"], result["high"]), (-1, 1))
        for draws in (99, 50_001, 100.0, True, None):
            with self.subTest(draws=draws), self.assertRaises(ValueError):
                paired_delta(*data, draws=draws)
        for seed in (None, 1.5, "42", False):
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                paired_delta(*data, seed=seed)

    def test_rejects_bad_keys_and_families(self):
        good = {"x": 0.5}
        family = {"x": "f"}
        bad = [
            ({}, {}, {}),
            ([], good, family),
            (good, {"y": 0.5}, family),
            (good, good, {}),
            (good, good, {"x": "f", "y": "f"}),
            ({" ": 0.5}, {" ": 0.5}, {" ": "f"}),
            ({1: 0.5}, {1: 0.5}, {1: "f"}),
            (good, good, {"x": ""}),
            (good, good, {"x": "\t\n"}),
            (good, good, {"x": None}),
        ]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                paired_delta(*data)

    def test_rejects_bad_scores_without_echoing_input(self):
        groups = {"secret-case": "secret-family"}
        good = {"secret-case": 0.5}
        for score in (
            True,
            False,
            -0.1,
            1.1,
            math.nan,
            math.inf,
            -math.inf,
            10**400,
            "0.5",
            None,
        ):
            bad = {"secret-case": score}
            for data in ((bad, good, groups), (good, bad, groups)):
                with self.subTest(score=type(score).__name__):
                    with self.assertRaises(ValueError) as caught:
                        paired_delta(*data)
                    self.assertNotIn("secret", str(caught.exception))

    def test_output_contains_no_input_strings(self):
        result = paired_delta(*build({"secret": [(0, 1)], "hidden": [(1, 1)]}))
        self.assertNotIn("secret", repr(result))
        self.assertNotIn("hidden", repr(result))


if __name__ == "__main__":
    unittest.main()
