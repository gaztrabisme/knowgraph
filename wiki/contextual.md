# Contextual retrieval experiment

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Sentence release](sentence-alignment.md) · [Independent comparison](context-eval.md)

**Keep legacy retrieval as the default.** The new profiles made it easier to find passages spanning an old cut. Both lost complete matches on ordinary probes. They remain explicit reader options.

## M7 · Format survey

The frozen input covers all 290 readable work and language editions of 110 works, including 39 recovered Vietnamese sources. The private `profiles.json` records source SHA, chapters, explicit markers, inherited roles, transitions and source barriers for each edition. There are 74 short editions and 144 with mixed body roles. Counts overlap. Heading cues appeared in 263 editions, prose in 271, questions in 110, answers in 127, verse in 19, examples in 116 and closings in 69. These are detector outputs. A heading or inherited speaker label can be mistaken, and an unmarked transition can go undetected.

Both new variants start from the same 227,920 released units. Offsets measure Unicode code points, end exclusive, in the original UTF-8 document identified by its hash. New intervals never bridge omitted text, control characters, chapter boundaries or a change in duplicate status. Contiguous short works stay together. For larger works, questions start a new group and answers can stay with the preceding question. Headings, stanzas, closing material near section ends, examples and paragraph breaks constrain where a group can end. Parent and child targets are 2,400 and 680 characters, scaled by 0.48 for Simplified Chinese. A single atomic unit can exceed the target.

## M8 · Independent sidecar

Structure applies those rules alone. Hybrid also compares two sentences on each side of an eligible prose or answer boundary using the frozen EmbeddingGemma 2 vectors. It subtracts mean cross-boundary affinity from mean within-side affinity, retaining local peaks at or above both 0.04 and the edition's 82nd percentile. There were 136,942 eligible sites, 22,418 peaks and 20,356 effective child starts attributable to that rule. Mandatory structural cuts take priority. A semantic decision can split a parent after 500 characters or a child after 120, with the same script scaling.

The local Qwen4-35B-A3B-oQ8e-BF16-PLE-BF16-MTP run on oMLX considered only 18 ambiguous boundaries, six per language. It sampled long editions where normalized two-sentence affinity fell near the decision threshold. Two local slots returned strict JSON keyed by boundary ID, with only that ID, KEEP or UNSURE permitted as the value. Six synthetic checks passed. The run proposed seven breaks and eleven joins, with six effective child starts attributed to the model. Usage including controls was 3,227 input and 4,902 output tokens. Generated prose never enters citations. Cached records use prompt version `discourse-v1` and digest `5d740f89a6471640af12e3785a223db1eeb30f3070c901222cfd74ae61784c78`. The normal build only replays the pinned answers.

| Gate A audit | Original | Structure | Hybrid |
| --- | ---: | ---: | ---: |
| Verified child spans | 34,701 | 43,174 | 52,365 |
| Parents | — | 20,026 | 27,637 |
| Children with strictly larger parent | — | 34,060 | 40,781 |
| Distinct atomic units partitioned exactly once | — | 227,920 | 227,920 |

The original view excludes 1,582 script-withheld passages and has no recovered additions. Original vectors come from the existing passage cache. New vectors are normalized sums of the exact constituent sentence vectors, so comparing variants also compares vector construction. All use exact cosine retrieval and SQLite FTS5 BM25 with shared multilingual keyword extraction, Vietnamese accent preservation and Chinese tokens. Each route takes at least 40 candidates and reciprocal rank fusion uses offset 60. There is no reranking. Context expansion follows retrieval and cannot raise the score. Gate A verifies the source interval, script and citation. It does not establish that a translation aligns or a passage answers a question.

## Reproduce privately

Run from the project in the configured local environment with the sentence release, original batch cache, Markdown sources and pinned proposal records present. A missing or altered release fails closed. The original index remains untouched.

```sh
python -B -m knowgraph.ingest --profile contextual
python -B -m knowgraph.ingest --profile contextual --audit
```

The private release under `$KNOWGRAPH_HOME/contextual/v1` occupies 1,044,257,555 bytes. Independent rebuilds took about 40 and 53 seconds and produced the same manifest SHA-256 `363ca22e764eab6a3da5e48414eb58cf6f8ccb63b82578f69f3efc802cd36693`. A differing rebuild cannot replace that snapshot. The reader can use `KNOWGRAPH_CONTEXT_HOME` for a separate private home containing the index and its sentence dependencies.

Use `knowgraph.contextual.search`, `read_chunk`, `get_chapter`, `iter_chunks` or `context` with the same explicit `profile` from `baseline`, `structure` or `hybrid`. The contextual API itself defaults to hybrid. The application retains legacy. The context response includes the child, its parent, neighbors and the original sentence alignment records with release quarantine applied. Candidate language overlaps are advisory.

For another domain, call `contextual_segmentation.segment_units(rows, doc, vectors, domain=ENGINEERING)` with ordered source intervals and normalized unit vectors. The synthetic engineering test groups requirements, design, test cases and references with its own heading, example and closing cues. A new corpus requires its own validated units, hashes and release version.

## M9 · Decision

The [frozen 96-probe comparison](context-eval.md) reused each exact query embedding across profiles, excluded recoveries and historical test evidence and scored by source interval. Outside 24 deliberately difficult old cuts, complete hits among three cards were 25, 21 and 21 of 72. On the hard cuts they were 0, 10 and 9. Warm p95 retrieval took 78.5, 89.0 and 102.1 ms excluding query encoding. Hybrid returned less surrounding text on ten shared hits. This diagnostic relies on copied phrases. It cannot establish real reader relevance. No human ratings or locked evaluation cases were used.

## Read-time groups and domain settings

There are two stored retrieval levels beneath the work, edition and chapter. Only children are ranked. A larger parent can supply context. Atomic sentence or verse units provide the precise evidence and candidate alignments. A heading is a label, with no fabricated hierarchy for missing subheadings. An optional read-time group can span several parents. It cannot alter a search result or its score.

Use `contextual.group(passage_id, profile=...)` or the `group` field in `contextual.context`. For a question, the expansion starts at the explicit speaker cue or its adjacent heading and follows the contiguous discussion up to the next question, heading, recognized closing or source barrier. Absolute Unicode offsets mark the question and answer separately only when both speaker cues occur. For verse, a section includes consecutive lines across stanzas and an adjacent heading. An edition with no internal poem headings can expose a longer anthology section. The reader should inspect the section before treating it as a single poem. Group IDs label context only. Citations retain their original child IDs.

The complete unit scan located 10,154 question-led groups, 9,887 with both markers, and 651 verse sections. Across all 130,240 children, every expansion was checked for literal containment of its child. Counts below are child spans with a strictly larger section, so multiple children can share one section. A card spanning several distinct exchanges receives no guessed expansion.

| Expanded child spans | Original | Structure | Hybrid |
| --- | ---: | ---: | ---: |
| Question-led exchange | 8,215 | 15,526 | 20,544 |
| Verse section | 170 | 1,577 | 1,577 |

The `Domain` settings define heading, closing and example patterns, target sizes and a semantic percentile and floor. Derive a separate configuration with `dataclasses.replace(ENGINEERING, child=540, parent=1900)` and supply it to `segment_units`. The engineering profile keeps Markdown backtick or tilde fences together, including longer blocks and text that resembles a heading or question. A fence extending beyond its closing line stays intact according to the supplied atomic boundaries. An unclosed fence runs to the end. An omitted span or chapter change inside a fence rejects that input. The study profile and immutable benchmark partitions do not use these engineering rules.
