"""Synthetic allocation and reproducibility tests. No inference or reader data."""

from hashlib import sha256
import json

import pytest

from knowgraph import recall, retrieval


def test_fusion_duplicate_credit_and_tie_break():
    assert recall.fuse(["z", "b"], ["a", "b"], 3) == ["b", "a", "z"]
    assert recall.fuse(["z", "b"], ["a", "b"], 1) == ["a"]
    with pytest.raises(ValueError, match="Duplicate"):
        recall.fuse(["a", "a"], [], 4)


def test_reservations_and_exhausted_channel():
    lexical = ["a", "b", "x", "y"]
    dense = ["c", "d", "x", "y"]
    assert recall.fuse(lexical, dense, 4) == ["x", "y", "a", "c"]
    assert recall.fuse(lexical, dense, 4, quota=True) == ["a", "c", "b", "d"]
    assert recall.fuse(lexical, ["a"], 4, quota=True) == lexical
    assert recall.fuse([], dense, 4, quota=True) == dense


def test_equal_language_slots_and_backfill():
    streams = {
        "en": ([], ["a", "b", "c"]),
        "vi": ([], ["f"]),
        "zh-Hans": ([], ["g", "h"]),
    }
    assert recall.combine(streams, None, "balanced", 6) == [
        "a",
        "f",
        "g",
        "b",
        "h",
        "c",
    ]
    assert recall.combine(streams, "vi", "balanced", 6) == ["f"]
    with pytest.raises(ValueError):
        recall.request(dict(query="test", language_filter="zh-Hant"))


def test_generation_never_reads_group_or_gold(monkeypatch):
    monkeypatch.setattr(recall, "DEPTHS", (2, 4))
    a = dict(
        query="synthetic", language_filter="zh", target_chunk_id="gold", group="en"
    )
    b = dict(a, target_chunk_id="other", group="vi")
    assert (
        recall.request(a) == recall.request(b) == recall.Request("synthetic", "zh-Hans")
    )
    lookup = {x: ("title", "zh-Hans") for x in "abcdef"}
    monkeypatch.setattr(retrieval, "lexical", lambda *args: list("abcd"))
    monkeypatch.setattr(retrieval, "_dense", lambda *args: list("defa"))

    def generate(row):
        return recall.generate(
            [recall.request(row)], None, None, [None], "title", lookup
        )

    assert generate(a) == generate(b)
    lookup["a"] = ("title", "en")
    with pytest.raises(ValueError, match="out of scope"):
        generate(a)


def test_scores_count_misses_and_require_full_baseline_order():
    pools = [{"rrf_40": ["x", "z"], "rrf_80": ["z", "x", "t"]}]
    labels = [dict(query="q", group="vi", target_chunk_id="t")]
    frozen = [dict(query="q", group="vi", gold="t", ids=["x", "z"])]
    result = recall.measure(pools, labels, frozen)
    assert result["total"]["all"] == 1
    assert result["hits"]["rrf_40"]["vi"] == 0
    assert result["hits"]["rrf_80"]["vi"] == 1
    frozen[0]["ids"].reverse()
    with pytest.raises(ValueError, match="order changed"):
        recall.measure(pools, labels, frozen)
    frozen[0]["group"] = "en"
    with pytest.raises(ValueError, match="case mismatch"):
        recall.measure(pools, labels, frozen)


def test_loader_rejects_changed_ids(tmp_path):
    folder = tmp_path / "main"
    folder.mkdir()
    file = folder / "candidates.json"
    ids = [str(i) for i in range(40)]
    file.write_text(json.dumps([{"rrf_40": ids}]))
    report = dict(
        baseline=recall.FROZEN["main"],
        sha256=sha256(file.read_bytes()).hexdigest(),
        total={"all": 1},
    )
    (tmp_path / "report.json").write_text(json.dumps({"main": report}))
    assert recall.load_ids(tmp_path, "main", "rrf", 40) == [ids]
    file.write_text("[]")
    with pytest.raises(ValueError, match="changed"):
        recall.load_ids(tmp_path, "main", "rrf", 40)
    with pytest.raises(ValueError, match="Unknown"):
        recall.load_ids(tmp_path, "../private", "rrf", 40)
