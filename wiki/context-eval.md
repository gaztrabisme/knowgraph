# Source interval probes for context retrieval

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Sentence alignment](sentence-alignment.md) · [Calibration sample](calibration-sample.md)

## Frozen protocol

Recorded at 18:21 local before seeing any new retrieval results. Seed `context-intervals-m9-v1` selects 96 distinct probes from the pinned original sentence corpus. Each target language (Vietnamese, English and Simplified Chinese) contributes eight single prose targets, eight structured targets, eight difficult boundaries and eight cross-language targets. Structured probes alternate between question and verse formats where available, filling shortfalls with questions or answers. Difficult targets require two consecutive units in the same section spanning a legacy cut. They intentionally stress old boundaries and must be reported separately. Cross-language cues use an independently frozen, direct one-to-one same-work proposal, four from each other language, preferring mixed discourse formats. These links are provisional. All eligible original books are PDF-derived. Do not claim a comparison of file formats.

Use short deterministic interior phrases unchanged across all retrieval arms. For a boundary use the first unit as the cue source. Do not use the previous pilot queries, human answers, private sessions or recovered editions. Bar the 72 earlier calibration units by identity, interval overlap and normalized text. Exclude the historical and pilot passage intervals from target and cue selection. Hash the private probes before searching. This is an exact-source diagnostic. A phrase copied from a text is easier to find than an independently worded question.

Run each of the three profiles under the same target language filter and no work filter. Use one shared query embedding, exact vector search, lexical ranking, the same candidate depth and fusion. No reranker or chat model participates. Rotate execution order, warm up all three and time retrieval separately from query encoding. Compare the same three result positions by source hash and offsets. Require literal text equality. Report single-card complete coverage, union coverage of the target interval in the first three results and excess characters outside the target in the best covering card. Include misses in the coverage denominator. Report latency with median and p95.

Recommend changing the default only if contextual retrieval improves complete hits outside the legacy-cut stress slice over both alternatives, avoids losses by target language in this ordinary comparison, improves or ties total interval coverage, keeps median excess on shared hits within 10% of both alternatives and stays within twice their p95 retrieval time. No human relevance claims, no changes to search defaults and no 300-case sampling follow from this diagnostic.

## Observed comparison

**Keep the original profile as the default.** The boundary probes account for the apparent overall gain. They were deliberately chosen where the older chunks split a target. On the other 72 probes both alternatives lost four complete hits. Neither can establish better retrieval from naturally worded questions.

The frozen [harness](../knowgraph/context_eval.py) selected 96 probes from 44 works. Target starts covered 43 prose, 22 question, 17 answer and 14 verse units. The 24 cross-language probes include nine prose, six question, seven answer and two verse units. All six translation directions contribute four cases. Source-interval retrieval does not test semantic equivalence or judge translations.

| Complete target in one of three returned cards | Original | Structure | Context |
| --- | ---: | ---: | ---: |
| All 96 | 25 | 31 | 30 |
| Prose, 24 | 12 | 9 | 9 |
| Structured, 24 | 11 | 11 | 10 |
| Cross-language, 24 | 2 | 1 | 2 |
| Difficult boundaries, 24 | 0 | 10 | 9 |
| Excluding difficult boundaries, 72 | 25 | 21 | 21 |
| Vietnamese excluding difficult boundaries, 24 | 7 | 6 | 5 |
| English excluding difficult boundaries, 24 | 10 | 7 | 7 |
| Simplified Chinese excluding difficult boundaries, 24 | 8 | 8 | 9 |

| Paired comparison | Original | Structure | Context |
| --- | ---: | ---: | ---: |
| Complete targets after joining intersections, 96 | 25 | 31 | 30 |
| Mean target characters covered | 30.31% | 32.29% | 31.86% |
| Mean target characters covered on difficult boundaries | 17.08% | 41.67% | 39.96% |
| Median excess characters, ten common hits | 264 | 314 | 197 |
| Warm median retrieval, ms | 50.4 | 57.6 | 61.8 |
| Warm p95 retrieval, ms | 78.5 | 89.0 | 102.1 |

On shared complete hits the context profile returned less extra text. Only ten probes qualified for that comparison. The context profile cleared both latency limits but failed the non-boundary quality gate and lost English and Vietnamese hits relative to the original.

## Reproduce locally

The private `evaluation/context-m9/probes.json` was frozen at 18:21 local on 2026-12-22 before retrieval ran. SHA-256 is `d62aff57d4ddd08c6939229abbf0d8af5dc1b8924d365b54fe752704b1a6a7cb`. Its query cue takes six central whitespace-delimited words or nine central Han characters with intervening punctuation, or the available shorter span. The boundary case uses adjacent units with no shared passage membership. The generator favors a wider spread of works within groups. It rejects matches against historical and pilot spans and the 72 earlier calibration units. The controls in [synthetic tests](../tests/test_context_eval.py) cover duplicates, overlapping offsets, ineligible sources and failure to satisfy the promotion rule.

Each [index profile](contextual.md) used the original language pool and 40 candidates per channel. SQLite FTS5 rank and exact cosine contributed reciprocal ranks with constant 60. Query vectors came from a single offline EmbeddingGemma 2 batch. The model load and batch took 8.628 seconds. Each arm was warmed once before timing, rotating order for each probe. Timings include retrieval and source hydration without parent expansion. They vary with load. The original arm is a mirror of the older chunk boundaries under this common scorer. Its timing does not measure historical Qdrant performance.

Run from this checkout with existing private data. Repeating the freeze must reproduce the same digest. Each measured run writes its own private JSON with a content-derived name and prints aggregates. The first observation has digest `8593918d99c832bfce7eb1de084b3bbe0205406d9bc2ce0abb63286a9356c962`.

```sh
export PYTHONPATH=.venv/site-packages
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 KNOWGRAPH_DEVICE=mps
export OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.context_eval freeze
"$py" -B -m knowgraph.context_eval run
```
