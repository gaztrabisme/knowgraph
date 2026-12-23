# M6 • Candidate recall by scope, depth and language

Owner • Project maintainer · Measured 2026-12-22 · [Original benchmark](benchmark.md) · [Reader trial](baseline.md) · [Resume point](active-work.md)

**Keep runtime defaults unchanged.** Test language balancing at depths 80 and 200 in a local reranking comparison. In the expanded scope, balancing at 80 made 15 of 22 designated passages available. At 200 it made 18 available. The original depth-40 search found 12. Only four appeared in the first three results at either larger depth. A larger pool leaves a separate ranking problem.

**Development evidence only.** The 22 retained questions refer to 16 distinct target IDs. The 16 synthetic probes refer to 16 distinct IDs. Ten targets overlap across the two sets, although no query text is identical. Together the sets exercise 22 distinct target passages. Repeated targets and related topics limit independence. Keep the two scores separate and reserve unseen labels for acceptance.

## What changed

The [offline runner](../knowgraph/recall.py) used the 22 retained diagnostic cases and 16 synthetic directional probes from the [first experiment](benchmark.md). It compared 4,604 Zhuan Falun passages with all 36,283 indexed passages. Each score counts a case once when its designated passage appears anywhere in the pool. Relevant alternate editions and other works receive no credit. The reader's private questions were excluded.

Each channel retrieved up to 200 results once. For pool size K, the runner used each channel's first K results and recomputed scores. Pools at different depths may therefore differ in order and membership. No ranker ran. All methods honored the original language filter whenever present.

- **RRF** sums 1/(60 + rank) over lexical and vector results, breaking ties by passage ID.
- **Quota** reserves each channel's first K/2 IDs, deduplicates and fills any remaining places by RRF. It sorts the selected set by RRF.
- **Balanced** uses the original RRF for language-filtered requests. For six unfiltered cases, it runs separate English, Vietnamese and Simplified Chinese searches and cycles through their lists in that order, skipping exhausted lists.
- **Both** applies the quota rule to each depth-K list before that language cycle. A language-filtered request simply uses the quota rule.

## Retained target counts out of 22

| Scope | Allocation | 40 | 80 | 120 | 200 |
| --- | --- | ---: | ---: | ---: | ---: |
| Main | RRF | 16 | 17 | 18 | 18 |
| Main | Quota | 16 | 18 | 18 | 18 |
| Main | Balanced | 18 | 18 | 19 | 20 |
| Main | Both | 18 | 19 | 19 | 20 |
| Expanded | RRF | 12 | 13 | 14 | 17 |
| Expanded | Quota | 12 | 13 | 14 | 17 |
| Expanded | Balanced | 13 | 15 | 15 | 18 |
| Expanded | Both | 13 | 15 | 15 | 18 |

Balancing at depth 40 recovered two additional main-work targets and one additional expanded-scope target without losing a previously available target. At depth 200 the expanded balanced pool retained all 12 original hits and added six. It covered 7/7 Vietnamese, 6/7 Simplified Chinese, 2/2 English and 3/6 unfiltered cross-language targets. A forced channel reservation improved the main-work count at 80 by one and added no expanded hits at any tested depth.

## Synthetic directional counts

The original requests restrict results to the target language. All four allocation methods yielded the same counts on these short topic cues. A cue match cannot certify a bilingual passage alignment.

| Scope and direction | Cases | 40 | 80 | 120 | 200 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Main VI → Hans | 8 | 8 | 8 | 8 | 8 |
| Main Hans → VI | 8 | 6 | 7 | 7 | 7 |
| Main combined | 16 | 14 | 15 | 15 | 15 |
| Expanded VI → Hans | 8 | 5 | 6 | 6 | 7 |
| Expanded Hans → VI | 8 | 6 | 6 | 6 | 6 |
| Expanded combined | 16 | 11 | 12 | 12 | 13 |

For the expanded directional probes, all gains from additional depth were VI → Hans. Even at depth 200, one VI → Hans and two Hans → VI targets remained absent. Diagnose those source spans and query cues independently. All 38 targets exist in the index. No reader-facing acceptance gate was measured.

## Decision and validation

Keep a work filter for a known title. For an unfiltered question, compare the existing depth-40 pool against balanced depths 80 and 200 before deployment. The two larger depths had the same expanded raw top-three score of 4/22 and the same directional top-three score of 6/16. At 120 there was no expanded coverage gain over 80. A 200-item rerank would examine five times as many candidates as the baseline. Measure actual latency, memory, verified top-three quality and sensitivity to order before accepting that cost.

The generator receives query text, language and work scope. Group labels and target IDs stay outside allocation. The harness writes ordered candidate IDs before scoring, checks all four historical artifact hashes and requires all 76 depth-40 baseline lists to match the original order. All 1,216 pools passed independent checks for uniqueness, requested size, work and language filters. Every balanced unfiltered pool gave each language a count within one place of the others.

Two local runs produced byte-identical files. Each reported zero Python socket attempts. The [six synthetic regression tests](../tests/test_recall.py) cover ties, reservations, backfill, strict filters, label independence, baseline drift and changed files. The cohort is small and already used for development. A held-out trial with approved bilingual labels remains necessary.

## Reproduce privately

Run from this checkout with the original cached model, registry, frozen benchmark files and index available. The command rebuilds in-memory vector clients from existing batches. It leaves application configuration and published indexes untouched.

```sh
../knowledge-base/.venv/bin/python -B -m knowgraph.recall
../knowledge-base/.venv/bin/python -B -m pytest -q -p no:cacheprovider tests/test_recall.py
```

Under `$KNOWGRAPH_HOME/recall`, trials `trial-ddiz5q82` and `trial-1cgt5mjo` each hold four candidate files plus `report.json`. The report SHA-256 is `d1af305f46d538319e89e1d553eeb8bf4850ddbc3af961df593fe83cc50af8e5`. It records the input and candidate hashes. Keep these files private. For later local comparisons, `load_ids(trial_path, scope, method, depth)` checks the recorded hashes and returns IDs in case order. Scopes are `main`, `main/pairs`, `expanded` and `expanded/pairs`. Methods are `rrf`, `quota`, `balanced` and `balanced_quota`.
