# Independent multilingual alignment audit

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Pilot evidence](alignment.md) · [Source registry](corpus.md)

## Checks fixed before the first build

The audit covers the isolated study index and its two target-language slots per passage. It excludes the held-out reader trial and the planned 300-case study.

- Reconstruct every registered source slice from its original UTF-8 document, chapter metadata and Unicode offsets. Check document hashes, work, edition, script and language. Require the same IDs as the index, exactly one slot per other language and zero certified links.
- Require reciprocal edges between eligible sources in permitted works. Check every target ID, language, score range and grouping. Count one-to-many and many-to-many alignment separately. Distinguish missing editions, script exclusions, uncertain relationships and works without any usable counterparts. Require stable ordered rows on independent replay.
- Compare target spans with the 25 [provisional pilot matches](alignment.md). Use the union of intersecting intervals from the same source hash and edition. Report full, partial and zero character coverage, extra characters and unavailable source revisions separately. Overlap alone cannot establish language equivalence.
- Use deterministic blinded local checks across English, Vietnamese and Simplified Chinese. Select the highest and lowest similarity proposed links in each unordered language pair, breaking ties by passage ID. Exclude pilot cases and compare whole blocks. Test positive, missing-line, addition and changed-fact controls first. Count disagreements and uncertainty separately. These extremes cannot estimate population accuracy.
- Test browser navigation, source links, script restrictions, escaped text and pilot deep links offline. Reject leakage of private grades, model votes or unrelated study history. Record defects and retest repairs.

**Supplement fixed before the second sample.** Pick one block at the median of its mean direct-edge cosine in each of 12 strata. Use the three alphabetically ordered language pairs and the four directional shapes 1:1, 1:N, N:1 and N:M. Break ties by block ID. Exclude pilot IDs and the first sample. Present unique members in original reading order. Separate full meaning, substantial partial translation, topic alone, unrelated text and uncertainty. If a new alignment pass is selected, sample changed blocks separately.

## Release findings

**Use the [reader](parallel-reader.md) for exploration.** Every displayed excerpt is an exact source slice. No bilingual edge is certified. Similarity missed some translations and linked two different passages in the stress sample. Even the strongest proposals sometimes covered only part of the meaning.

The [auditor](../knowgraph/parallel_audit.py) checked 36,283 original IDs, document hashes, offsets, stored titles, language filters and 72,566 target slots. All four [builds](parallel-corpus.md) passed independent cosine, margin, neighboring evidence, reciprocal block, contiguity and ordering checks. The combined build keeps 807 duplicate slices as source records and excludes their surplus occurrences from pairing. It adds 359 pooled blocks between independent flanking anchors.

| Candidate | Linked slots | Reference characters covered | Extra characters returned |
| --- | ---: | ---: | ---: |
| Baseline | 35,355 | 8,474 | 1,445 |
| Layout | 37,715 | 8,474 | 1,445 |
| Windows | 35,736 | 9,193 | 1,684 |
| Combined | 38,119 | 9,193 | 1,684 |
| Filtered reader | 38,115 | 9,193 | 1,684 |

The denominator is 21,418 characters across 24 comparable pilot references. A separate archived HTML reference has no matching registry revision. All four candidates and the release covered 17 references partially and missed seven entirely. None covered a complete interval. These results measure direct links from one source slice. Neighboring reading context may extend beyond them.

| Direction | One-to-one proposals | Multi-passage slots | Uncertain | Missing edition | Withheld |
| --- | ---: | ---: | ---: | ---: | ---: |
| EN → VI | 2,052 | 1,892 | 3,523 | 857 | 8 |
| EN → Hans | 4,607 | 1,650 | 1,889 | 171 | 15 |
| Hans → EN | 4,607 | 2,516 | 3,182 | 0 | 1,569 |
| Hans → VI | 3,821 | 2,647 | 2,888 | 950 | 1,568 |
| VI → EN | 2,052 | 3,577 | 10,302 | 138 | 8 |
| VI → Hans | 3,821 | 4,873 | 6,831 | 543 | 9 |

Hans denotes Simplified Chinese. Withheld slots include both target slots of 1,582 script-excluded sources, nine target-script cases and four semantic conflicts. The release retains 22,222 reciprocal pairs across 17,527 navigation groups.

## Semantic checks and exclusions

The local Qwen4 35B model on oMLX 0.8.7 received only language tags and both excerpts. Strict JSON enforcement, warning headers, batch tokens and decisions were checked. The initial six synthetic controls passed. In the supplementary rubric, one synthetic topical pair was classified as unrelated. I clarified that a shared subject without translated claims counts as topical and repeated the four controls before study checks. All four passed for each supplementary run.

| Blinded sample | Complete | Partial | Different | Topic only |
| --- | ---: | ---: | ---: | ---: |
| Baseline extremes | 1 | 3 | 2 | Not distinguished |
| Baseline medians | 0 | 12 | 0 | 0 |
| Changed combined medians | 0 | 11 | 0 | 0 |

The changed set had no new eligible EN–VI one-to-one block. Two conflicts persisted from the baseline into the combined build. The private rejection list binds those two pairs to the exact combined digest. The release suppresses both directions and recomputes groups. All raw builds remain unchanged. The checks deliberately sample a few positions. One judge and small deterministic samples cannot estimate a false-positive rate or certify wording.

## Remaining work and replay

Of 118 registry records, 56 have all three languages, 40 have two and 10 have one. **Twelve entire works lack an included edition.** All 12 have a skipped Vietnamese web shell and neither other language. Four have May archive review leads. Eight have no exact URL match. Five singleton works share normalized headings with other works, but no singleton shares a complete normalized passage of at least 120 characters with another work. Check titles, dates and edition context manually before considering aliases. The private `alignment/audit/work-gaps.json` stores all 22 IDs, registry pointers, source gaps and heading leads.

The browser audit reconciled all 34,701 displayed sources across 106 works against the filtered API. The linked pilot preserved all earlier data. Isolated Chromium navigated 60 of 60 deep links at phone and desktop widths. Displayed targets agreed with direct edges. No page errors, external requests or horizontal overflow occurred in that check. A synthetic markup string stayed inert in search.

```sh
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.parallel_audit --reader
"$py" -B -m knowgraph.parallel_audit --check-sample
"$py" -B -m pytest -q tests/test_parallel_audit.py
```

The first command checks the selected release. Use `--sidecar` with an absolute research database path instead of `--reader` to audit an unfiltered build. The sample command replays existing local evidence without inference. Keep all private reports outside the checkout.
