# M6.2 • Blinded passage review

Owner • Project maintainer · Last reviewed 2026-12-22 · [Index](index.md) · [Evaluation plan](evaluation.md) · [Scoring](evaluation-run.md)

**38 historical cases are ready for private review. Zero have human labels or approvals.** The first pass has 218 question–passage pairs, typically five per case, with a range of 3–13. It measures relevance inside a truncated pool. Any positive evidence outside that pool is unknown. Keep results separate from full-pool scores and release decisions.

## Review one case offline

Run from the project environment. Keep preview, ratings and results in the private data home. The first two commands after setup reproduce existing versions. Preview shows the first case by default. Use `--case` with another case ID or `--offset` to page through a batch. Resubmitting a version with additional judgments skips completed items on the next preview for that reviewer.

```sh
umask 077
KG="${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}"
full=$(python -B -m knowgraph.annotations prepare --trial "$KG/recall/trial-ddiz5q82")
short=$(python -B -m knowgraph.annotations shortlist "$full")
python -B -m knowgraph.annotations preview "$short" --reviewer owner --limit 13
```

Write a private `$KG/ratings.jsonl` with one JSON object per reviewed passage. Copy both IDs from the preview. This synthetic row illustrates the fields.

```json
{"case_id":"example","passage_id":"p1","grade":2,"wording":true,"translation":false,"authority":true,"unanswerable":false}
```

Give 3 for sufficient direct evidence, 2 for useful partial evidence, 1 for a topical association and 0 for irrelevant, contradicted or wrong-scope evidence. Grades 2–3 count as relevant. Judge exact wording, translation equivalence and source authority independently. False means unestablished. Assess unanswerability for the whole question against the requested scope. Missing results alone cannot establish it. Repeat the same decision on each row. Leave uncertain cases pending.

Set `case_id` to the reviewed case. Use `unanswerable` instead of `answerable` only for an explicit negative with every grade below 2.

```sh
rated=$(python -B -m knowgraph.annotations submit "$short" "$KG/ratings.jsonl" --reviewer owner)
approved=$(python -B -m knowgraph.annotations approve "$rated" --case "$case_id" --decision answerable)
python -B -m knowgraph.evaluate --version "${approved##*/}" --replay
```

For another batch, start with the latest returned directory. Approval requires every candidate in that case. Missing or conflicting judgments remain withheld. To review the full pool, start a separate branch from `$full`. Shortlist decisions never modify that version.

## Provenance and limits

The [review tool](../knowgraph/annotations.py) pooled all [recall variants](recall.md) by query and language filter. It deduplicated 8,829 passage IDs, withheld 399 by script checks and retained 8,430 spans across 203 source hashes, yielding 13,982 pairs. Each source is checked against the local Markdown hash and exact half-open Unicode offsets. Preview includes edition, language, work and chapter. It shuffles by reviewer, prioritizing the union of top-three results while hiding rank, method, designated targets and other votes.

Both trials reproduced the same SHA-256 directories under `$KG/annotations`. Full starts with `c1bd318b1796` and shortlist with `c17b276db9c9`. Every change creates a read-only snapshot linked to its parent digest. Loading verifies canonical bytes and source integrity. No study index changes occur.

**Proposed policy.** A single explicit owner review supports formative analysis. For locked cases require independent complete votes under two distinct IDs. IDs are local attestations. Reviewers must work independently. Resolve disputes only with an owner vote and explicit `--adjudicate`. Keep rationale privately. The [tests](../tests/test_annotations.py) check incomplete, conflicting and repeated votes.

The planned 300 cases comprise development (`train`, 150), validation (`dev`, 75) and locked test (`test`, 75). Keep them together in one version for split checks. The private store checks against the historical pool. It blocks shared family, concept, normalized query, candidate ID, text or overlapping source intervals across splits, including distractors. Group paraphrases and translations by hand before splitting. Separately check exposure to the [15-question reader trial](baseline.md). All 38 old cases remain diagnostic.
