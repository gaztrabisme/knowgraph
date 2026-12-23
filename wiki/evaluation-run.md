# M6.3 • Retrieval evaluation

Owner • Project maintainer · 2026-12-22 · [Candidate study](recall.md) · [Original benchmark](benchmark.md) · [Reader trial](baseline.md)

**Keep retrieval defaults unchanged.** A larger pool made six more designated passages reachable in expanded search. Just one additional case reached the first three positions. The historical questions have no approved relevance judgments. These results are development diagnostics.

## Paired diagnostic results

The [offline evaluator](../knowgraph/evaluate.py) compared the frozen RRF pool of 40 against language-balanced pools of 80 and 200. Each triple below gives counts in that order. Coverage counts one designated ID anywhere in each method's own pool. Its change combines allocation and depth. The common top-three cutoff tests the first results under the same display limit.

| Scope and questions | Cases | Pool hits | Hits in first 3 | Coverage change at 80, points and 95% interval | Coverage change at 200, points and 95% interval |
| --- | ---: | --- | --- | --- | --- |
| Main, retained | 22 | 16 / 18 / 20 | 9 / 9 / 9 | +9.1 [0, 20.8] | +18.2 [4.5, 32.0] |
| Expanded, retained | 22 | 12 / 15 / 18 | 3 / 4 / 4 | +13.6 [0, 33.3] | +27.3 [8.3, 50.0] |
| Main, synthetic directional | 16 | 14 / 15 / 15 | 8 / 8 / 8 | +6.25 [0, 18.75] | +6.25 [0, 18.75] |
| Expanded, synthetic directional | 16 | 11 / 12 / 13 | 6 / 6 / 6 | +6.25 [0, 18.75] | +12.5 [0, 31.25] |

Both changes use RRF 40 as reference. In expanded retained search the top-three difference for either challenger was +4.5 percentage points [0, 15.8]. All other top-three comparisons tied case by case. At a common cutoff of 40, expanded retained hits were 12 for all three arms. Direct mean reciprocal rank through ten was 0.195 / 0.201 / 0.201 there. The private summary includes eligible counts, wins, ties, losses and all pairwise deltas. Unsupported depths are null.

The [paired estimator](../knowgraph/paired.py) resamples whole families with replacement 2,000 times using seed 42. It takes percentile intervals on the case-weighted mean difference. Each historical set has 16 distinct designated IDs, which serve as families. Ten IDs overlap across the sets, although no query text repeats across them. Keep the sets separate. Small, previously examined samples and unadjusted comparisons limit interpretation. An interval from identical case outcomes does not establish equivalence.

## Reviewed evidence

The [annotation workflow](../knowgraph/annotations.py) validates version hashes, source identity, split isolation, reviewer decisions and explicit approval. Use train for development, dev for validation, test for the locked set and diagnostic for historical questions. A locked item needs two independent reviewers. Conflicts require explicit owner adjudication. The evaluator withholds unresolved cases and rejects invalid bundles. Its reviewed comparisons use the declared family and the shared eligible cases for each pair and metric. Fewer than two families gives null interval bounds.

- **Verbatim evidence.** Match source SHA-256, edition, work, language and character offsets. Text must match the reference exactly over the intersection. A larger excerpt may contain the whole reference. Separate excerpts can jointly cover it, receiving credit at the first rank that closes the gap. Never match by child ID alone. Overlapping same-grade references count once. Conflicting overlapping grades withhold the case. Repeated results occupy ranks without extra gain.
- **Judged metrics.** Pooled recall at 3, 40, 80 and 200 counts distinct recovered grade-2 or grade-3 units divided by all such units in the approved pool. Corpus-wide recall remains unknown. MRR@10 uses the first such unit. nDCG@5 uses gain 2^grade − 1, logarithmic discount and the sorted ideal over distinct reviewed units. Grade 1 contributes only to graded gain. Each rank earns at most the largest newly covered gain. Relevance never certifies translation, wording or authority automatically.
- **Unknowns.** Any unjudged result or unresolved fragment within a cutoff withholds that metric for that case. The summary reports affected result counts and eligible case counts separately. An absent or null ranking is missing. An explicit empty list is a completed search with no hits. A null list element reserves a withheld position. A shortlist can leave many longer prefixes unscorable. Approved unanswerable cases have a separate abstention check only when an explicit boolean is supplied. An empty result alone never proves abstention.

## Private replay

Run from the checkout. Every invocation creates a new private directory under `$KNOWGRAPH_HOME/evaluation` and prints its name. Keep all raw rankings, case IDs, passages and approvals outside this repository.

```sh
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.evaluate
"$py" -B -m knowgraph.evaluate --version "$VERSION" --replay
"$py" -B -m knowgraph.evaluate --version "$VERSION" --rankings submissions.json
```

Use a saved annotation version digest for `VERSION`. The first command reproduces the paired diagnostics. The second reconstructs historical rankings by query and filter, retaining excluded positions. Both the full and shortlist queues were exercised before any approvals. All 38 cases were unresolved and every judged score was null. No synthetic labels were added to those queues.

For other reviewed cases use the third command. Supply a JSON object with `version`, `split` and `arms`. Each arm name (`rrf_40`, `balanced_80` or `balanced_200`) maps case IDs to complete ordered lists of source spans. Each span carries `source_sha256`, `edition`, `work_id`, `lang`, `start_offset`, `end_offset` and `text`. The optional `abstained` object maps arm names to case IDs and explicit booleans. Relative paths start in the private data home. The [synthetic tests](../tests/test_evaluate.py) include a complete review, version, approval and scoring example.

The diagnostic `summary.json` SHA-256 was `96e39f7791076d3cccb8c499d476c376d56e4efc1cbd22d821a9502fd7d9d3ac`. A separate host replay reproduced it. No production setting changed.
