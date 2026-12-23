"""Synthetic span, incompleteness and paired-family checks."""

import math
import pytest
from knowgraph import evaluate as ev


def span(start=4, end=8, **override):
    row = dict(
        passage_id="p1",
        work_id="w",
        chapter_id="ch",
        lang="en",
        edition="v1",
        source_sha256="a" * 64,
        start_offset=start,
        end_offset=end,
        text="one line and two more words"[start:end],
    )
    return {**row, **override}


def data(*, approved=True, unanswerable=False):
    case = dict(
        id="q1",
        query="test",
        language_filter="en",
        family="f1",
        concept="c1",
        split="dev",
        candidate_ids=["p1"],
        approved=approved,
        adjudicator=None,
        unanswerable=unanswerable if approved else None,
    )
    label = dict(
        case_id="q1",
        passage_id="p1",
        reviewer="owner",
        grade=0 if unanswerable else 3,
        wording=True,
        translation=False,
        authority=True,
        unanswerable=unanswerable,
    )
    return dict(
        cases=[case],
        version="c" * 64,
        spans=[span()],
        judgments=[label] if approved else [],
    )


def submission(rows):
    return dict(version="c" * 64, split="dev", arms={"rrf_40": {"q1": rows}})


def test_changed_chunk_id_and_boundaries():
    s, u = ev.score_spans([(span(), 3)], [span(2, 10, passage_id="different")], 40)
    assert s["pooled_recall@3"] == s["ndcg@5"] == s["mrr@10"] == 1
    assert s["pooled_recall@80"] is None
    assert u["3"] == 0
    s, u = ev.score_spans([(span(), 3)], [span(1, 6), span(6, 11)], 80)
    assert s["pooled_recall@3"] == 1 and s["mrr@10"] == 0.5
    assert s["ndcg@5"] == pytest.approx(1 / math.log2(3))
    assert s["pooled_recall@200"] is None


@pytest.mark.parametrize(
    "wrong",
    [
        span(lang="vi"),
        span(edition="v2"),
        span(source_sha256="b" * 64),
        span(0, 6),
        span(work_id="other"),
    ],
)
def test_matching_id_does_not_certify(wrong):
    score, unknown = ev.score_spans([(span(), 3)], [wrong], 200)
    assert all(v is None for v in score.values())
    assert unknown["3"] == 1


def test_disputed_text_or_overlapping_evidence():
    with pytest.raises(ValueError):
        ev.score_spans([(span(), 2)], [span(text="fake")], 40)
    assert ev.score_spans([(span(), 3), (span(6, 10), 0)], [span()], 40) is None
    scores, _ = ev.score_spans(
        [(span(), 3), (span(6, 10), 3), (span(13, 16), 2)],
        [span(), span(6, 10), span()],
        40,
    )
    assert scores["pooled_recall@3"] == 0.5
    assert scores["ndcg@5"] == pytest.approx(7 / (7 + 3 / math.log2(3)))


def test_topical_gain_and_partial_judgments():
    scores, unknown = ev.score_spans(
        [(span(), 1), (span(13, 16), 2)],
        [span(), span(), span(13, 16), span(20, 23)],
        80,
    )
    assert scores["pooled_recall@3"] == 1
    assert scores["mrr@10"] is None and scores["ndcg@5"] is None
    assert unknown["3"] == 0 and unknown["5"] == 1
    scores, _ = ev.score_spans(
        [(span(), 1), (span(13, 16), 2)], [span(), span(13, 16)], 80
    )
    assert scores["mrr@10"] == 0.5
    assert scores["ndcg@5"] == pytest.approx(
        (1 + 3 / math.log2(3)) / (3 + 1 / math.log2(3))
    )


def test_unreviewed_and_adjudication():
    report = ev.judged(data(approved=False), submission([span()]))
    assert report["withheld_cases"]["unresolved"] == 1
    assert report["means"]["rrf_40"]["ndcg@5"]["mean"] is None
    dataset = data()
    dataset["cases"][0]["split"] = "test"
    sub = submission([span()])
    sub["split"] = "test"
    with pytest.raises(ValueError):
        ev.judged(dataset, sub)
    dataset["judgments"].append(
        dict(dataset["judgments"][0], reviewer="second", grade=0)
    )
    with pytest.raises(ValueError):
        ev.judged(dataset, sub)
    dataset["cases"][0]["adjudicator"] = "owner"
    assert ev.judged(dataset, sub)["means"]["rrf_40"]["ndcg@5"]["mean"] == 1


def test_abstention_separate_and_explicit():
    sub = submission([])
    sub["arms"]["balanced_80"] = {"q1": []}
    sub["abstained"] = {"balanced_80": {"q1": True}}
    result = ev.judged(data(unanswerable=True), sub)
    assert result["means"]["rrf_40"]["abstention_correct"]["mean"] is None
    assert result["means"]["balanced_80"]["abstention_correct"]["mean"] == 1
    assert result["means"]["balanced_80"]["mrr@10"]["mean"] is None
    sub["abstained"]["rrf_40"] = {"q1": False}
    assert (
        ev.judged(data(unanswerable=True), sub)["means"]["rrf_40"][
            "abstention_correct"
        ]["mean"]
        == 0
    )


def test_null_missing_empty_and_stale_versions():
    sub = submission(None)
    sub["arms"].update(balanced_80={}, balanced_200={"q1": []})
    report = ev.judged(data(), sub)
    assert report["missing_rankings"] == {"rrf_40": 1, "balanced_80": 1}
    assert report["means"]["balanced_200"]["pooled_recall@3"]["mean"] == 0
    assert report["paired"]["balanced_200_minus_rrf_40"]["ndcg@5"] is None
    with pytest.raises(ValueError):
        ev.judged(data(), dict(sub, version="bad"))
    with pytest.raises(ValueError):
        ev.judged(data(), dict(sub, split="test"))


def test_only_shared_cases_in_paired_metrics():
    rows = {
        "a": {"1": {"hit": 1}, "2": {"hit": None}},
        "b": {"1": {"hit": 0}, "2": {"hit": 1}},
    }
    result = ev.summarize(rows, {"1": "same", "2": "same"})
    paired = result["paired"]["b_minus_a"]["hit"]
    assert paired["cases"] == paired["groups"] == 1
    assert paired["low"] is paired["high"] is None
    assert paired["delta"] == -1


def test_private_review_to_scoring_cli(tmp_path):
    from knowgraph import annotations as ann
    import json
    import os
    import sys
    import subprocess

    root = tmp_path.resolve() / "private-annotations"

    def store(dataset):
        return ann.load_version(ann.save_version(root, dataset))

    initial = store(data(approved=False))
    rating = {k: v for k, v in data()["judgments"][0].items() if k != "reviewer"}
    reviewed = store(ann.submit(initial, "owner", [rating]))
    approved = store(ann.approve(reviewed, "q1", False))
    sub = submission([span(0, 6), span(6, 9)])
    sub["version"] = approved["version"]
    (tmp_path / "ranking.json").write_text(json.dumps(sub))
    out = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "knowgraph.evaluate",
            "--version",
            str(root / approved["version"]),
            "--rankings",
            "ranking.json",
        ],
        env=dict(os.environ, KNOWGRAPH_HOME=str(tmp_path.resolve())),
        capture_output=True,
        check=True,
        text=True,
    )
    report = json.loads(
        (tmp_path / "evaluation" / out.stdout.strip() / "summary.json").read_bytes()
    )["judged"]
    assert report["means"]["rrf_40"]["mrr@10"]["mean"] == 0.5
    assert report["means"]["rrf_40"]["pooled_recall@3"]["mean"] == 1


def test_held_rank_never_compacted():
    result = ev.judged(data(), submission([None, span()]))
    assert result["means"]["rrf_40"]["ndcg@5"]["mean"] is None
    assert result["unjudged_results_by_cutoff"]["rrf_40"]["3"] == 1
