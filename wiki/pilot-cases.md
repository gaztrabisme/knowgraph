# M6 • Private judge calibration cases

Owner • Project maintainer · Checked 2026-12-22 · [Resume point](active-work.md) · [Review protocol](annotations.md) · [Metrics](evaluation-run.md) · [Recall experiment](recall.md)

**The private pilot contains 50 synthetic questions and 200 distinct passages across 43 works.** Each question has four candidates. The snapshot starts with zero ratings, approvals or answerability decisions. Use it to compare grading behavior and investigate disagreements. Keep it out of reader acceptance tests and retrieval quality estimates.

## Composition

| Question type | Cases | Evidence requested |
| --- | ---: | --- |
| Vietnamese | 8 | Vietnamese |
| Simplified Chinese | 6 | Simplified Chinese |
| English | 4 | English |
| Vietnamese to Simplified Chinese | 8 | Simplified Chinese |
| Simplified Chinese to Vietnamese | 6 | Vietnamese |
| Across works | 6 | Two cases per language with four distinct works each |
| Wording and nuance | 4 | Simplified Chinese |
| Structure | 4 | Two poems and two question–answer passages across Vietnamese and English |
| Ambiguous or potentially unsupported | 4 | Two Vietnamese, one English, one Simplified Chinese |

The [builder](../knowgraph/pilot_cases.py) checks a fixed, privately authored set of original questions. It uses no reader history or personal examples. The nine groups describe intent and give no answer key. A cross-language result cannot certify translation equivalence on its own. The structural checks require multiple lines from Hong Yin or both speaker markers. These are formatting checks only. Images require a separate visual review.

## How candidates were selected

1. Retrieve up to 200 IDs per channel from the [36,283 indexed passages](benchmark.md) with the requested language. Restrict the two poem requests to Hong Yin. Freeze SQLite FTS5, offline EmbeddingGemma 2 and reciprocal rank fusion lists. The fusion score sums 1/(60 + rank) with ties broken by passage ID.
2. Exclude every historical candidate, including held IDs. Exclude matching normalized text, overlapping intervals in the same source and script failures. Verify each selected passage against the reviewed registry, source SHA-256 and exact Unicode offsets. Preserve work, edition, chapter, language and original text. No acquisition candidates enter the pilot.
3. Prefer one eligible passage each from fusion, keyword and dense ranks, then a possible distraction from fusion positions 16–50. Backfill from fusion or dense results if needed. Reject repeats across the entire pilot. Reorder by a case-specific hash and keep method, original rank and slice out of grading prompts.
4. The final evidence contains 84 Simplified Chinese, 80 Vietnamese and 36 English passages. Exactly 61 selected pairs were in the original fused top three and 73 were at positions 16–50. Their actual relevance is unknown. Independent judge shuffles happened to give the same order once in 50 cases.

## Selection effects

The 22 older questions used 16 distinct targets. The 16 directional probes used 16, with ten shared. All 22 unique targets were already among 8,829 historical candidate IDs, including 399 withheld IDs. The pilot excluded that entire set. No normalized question matched the old 38. Similar topics and paraphrases still require human review.

| Fused prefix | Available positions | Removed by historical ID | Of those, designated target positions | Questions losing the whole prefix |
| --- | ---: | ---: | ---: | ---: |
| 3 | 150 | 44 | 0 | 4 |
| 40 | 1,980 | 589 | 1 | 0 |
| 200 | 9,691 | 2,805 | 11 | 0 |

Prefixes count positions in the frozen depth-200 order. Some filtered pools are shorter than the requested depth. Across all three lists, 10,134 unique IDs appeared. After excluding 2,624 previously seen IDs, one additional duplicate and 391 script failures, 7,118 remained before structural, diversity and within-pilot checks. Nine of the 106 remaining top-three positions failed script checks. This deliberately changes the evidence distribution. Do not infer production precision, candidate recall or a model promotion decision from these grades.

## Offline replay

From the project checkout on the machine with the private inputs, run the following.

```sh
umask 077
../knowledge-base/.venv/bin/python -B -m knowgraph.pilot_cases
```

The data home defaults to `~/Documents/Study/knowgraph-data` and follows `KNOWGRAPH_HOME`. Keep `pilot/questions.json`, `pilot/frozen.json`, `pilot/summary.json` and `pilot/version.txt` there. Replay checks frozen input hashes and reproduces the same read-only snapshot under `annotations/` with digest prefix `c17d1721f1e1`. No model is needed for replay from frozen IDs. The initial freeze used only the cached query encoder. No cloud or external requests are required.

The [annotation store](../knowgraph/annotations.py) now checks the pinned pilot and historical versions on save and load for development, validation and locked cases in the private store. It rejects shared family, concept, normalized question, passage ID, normalized text and overlapping source intervals. Keep the snapshots available. A missing or altered baseline blocks new real cohorts. The [regression tests](../tests/test_pilot_cases.py) use synthetic fixtures and leave the private datasets untouched.
