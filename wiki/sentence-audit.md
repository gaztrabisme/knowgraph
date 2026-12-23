# Independent sentence alignment audit

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Earlier alignment checks](parallel-audit.md) · [Pilot references](alignment.md)

## Criteria frozen before the first sentence build

**Require both character precision and recall to improve.** Replay the 24 comparable pilot references from the earlier release on exactly the same source intervals. Use the union of direct Vietnamese intervals in the reference edition and source revision. Count all returned characters outside the reference as extra, including returns against another revision. Count overlapping spans once. Precision is covered characters divided by covered plus extra. Recall is covered divided by 21,418. The earlier release covered 9,193 characters with 1,684 extra. Keep the unavailable archive revision separate. Do not tune against this replay.

- Reconstruct each approved Unicode interval from hashed local source bytes and exact edition, language, chapter and work metadata. Require script-safe visible text. Reconcile gaps, repeated layouts and all clipped passage memberships. Keep excluded sources and earlier rejected relationships out of new results.
- Verify each recovered edition against a recorded acquisition address, archive digest, original publication identity and reproducible extraction. Missing evidence stays unresolved. Keep edition replacement, substring matching and translation equivalence separate.
- Require reciprocal direct edges, consistent relation shape and interval ordering, exact slot accounting, no inferred transitive links and no automatic certification. Compare independent readbacks. Check the released reader, real navigation, source links, inert markup and absence of nonlocal requests.
- Freeze a blinded nonpilot comparison for EN↔VI, EN↔Hans and VI↔Hans. Within each pair, take the smallest deterministic SHA-256 sample key per applicable stratum for new links from previously unlinked sources and revised links from already linked sources. Exclude pilot sources and targets. Present complete source and target evidence to local Qwen4 without questions, titles, scores, status or model answers. Score complete meaning, substantial partial overlap, topic alone, different or uncertain. Compare earlier evidence for the same source when available. Run positive and negative controls first. Record missing strata, preserve uncertain results and withhold subject-only or contradictory pairs. This small screen cannot establish population accuracy.

At 11:55, before matrix scoring, add two separate risk checks if eligible. Use the same ordering on new cross-publication links and new same-work recovered links, excluding the six main sample sources. Keep pilot exclusion and the same blinded comparison and withholding rules. The archived supplemental excerpt stays outside this comparison.

## Reproduction

Use the project environment with the original local archive at its documented paths. Set `OMP_NUM_THREADS=2`, `VECLIB_MAXIMUM_THREADS=2` and `OPENBLAS_NUM_THREADS=2` for bounded CPU replay. The default input folder is `~/Documents/Study/knowgraph-data/sentences`. Private audit results live in its `audit/` subfolder.

- Run `python -B -m knowgraph.sentence_audit --screen` only for the first complete experimental snapshot with an idle local Qwen4 server. Two concurrent requests at most. Four synthetic cases must return their intended categories. Preserve model conditions and schema-checked responses by request digest. Hold the affected bilingual block in both directions and dependent windows after a topic-only, incompatible or uncertain result. Never silently replace an audit or queue.
- Omit `--screen` for CPU-only replay. Add `--release` to verify the pinned default API or `--reader` for the API and every generated HTML record after the browser build. Missing caches, changed sources and changed model conditions during screening stop the check.
- Treat a source slot as accessible if at least one direct target survives. Compare original source slots separately from added editions. Character overlap uses full targets visible in passage mode after clip suppression. An overlapping translation can still omit a clause. A visible link alone establishes neither correctness nor completeness.

## Results · 2026-12-22

The [sentence reader](sentence-reader.md) clears both predeclared character checks for exploratory use. Retain the [passage reader](parallel-reader.md) for comparison. The diagnostic set is small, model-assisted and already seen. It cannot establish corpus-wide accuracy or replace independent review.

| Same 24 provisional references | Earlier release | Sentence release |
| --- | ---: | ---: |
| Covered characters of 21,418 | 9,193 | 13,085 |
| Extra characters | 1,684 | 597 |
| Character precision | 84.52% | 95.64% |
| Character recall | 42.92% | 61.09% |
| Partial / no overlap | 17 / 7 | 22 / 2 |
| Exact extents | 0 | 0 |

The independent source replay covered 36,283 previous passages and 2,531 recovered units. All 227,920 units and 254,227 memberships reproduced at Unicode offsets with zero non-whitespace gaps. The check confirmed 4,573 duplicate layout units without links and 26,109 short clips without translation suggestions. It verified 33 May transcriptions, one linked PDF and five separately labeled anthology glosses. Eleven Vietnamese shells remain held. Both saved copies reproduce the separate 781-character archive excerpt. Eight of 118 registry works still have no represented edition.

The [engine](sentence-alignment.md) evidence replay checked raw cosine, independent competitors and ordered support on 260 comparison slices, with 582 pooled windows and eight dated cross-publication comparisons. Qwen4 passed four controls. Of six main current examples, one had complete meaning, four substantial partial overlap and one only a shared subject. The latter EN↔VI pair was withheld in both directions. All three older counterparts were partial. The two separate recovery and cross-publication examples appeared complete to the model. No result is certified.

After withholding, 205,805 of 455,840 directional unit slots link to at least one target. The original passage set retains 36,344 previously accessible slots, gains 17,365 and loses 1,771. This gives 53,709 linked original slots versus 38,115 before, plus 1,818 with a recovered source. Pre- and post-review character scores agree. See private `metrics.json` for totals, snapshot and quarantine digests.

The default API and generated pages passed independent replay. The reader showed 37,232 eligible passages from 38,814 total, including recoveries. Offline Chromium opened all 110 works and all 60 read-only pilot links with alternating mobile and desktop viewport sizes. It verified displayed source, every restored edition in continuous mode, four short clips, five reciprocal navigations, four cross-publication jumps and malformed IDs. No external requests, script errors, policy violations or horizontal overflow appeared. The generated pilot page contains only the expected reading prompts, short aids and links. Private `api.json` and `reader-7197422f…json` identify the checked release.
