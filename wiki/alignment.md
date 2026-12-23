# M6 • Locating Vietnamese source passages

Owner • Project maintainer · Checked 2026-12-22 · [Owner review](pilot.md) · [Selection](pilot-cases.md) · [Corpus](corpus.md) · [Resume point](active-work.md)

**Keep three questions separate.** Which edition contains these words? Does its text cover the entire original passage? Does that passage answer the study question? Source checks address the first question. A local model screens the second. The reader rates the third. A model match remains provisional.

## What the source search found

The 60-row deck includes 20 original Vietnamese passages. The [alignment builder](../knowgraph/alignment.py) examined the other 40, split evenly between English and Simplified Chinese. Of these, 38 had an included Vietnamese edition under the same work ID across 22 works. The 38 initial spans all came from registry Markdown. The 37 cases with a disjoint alternative retain it for diagnosis. No alternative is automatically displayed.

- **One extraction gap.** The registered Vietnamese version of the United States conference volume started at the second lecture. One result with very weak word overlap nevertheless ranked first in vector search. Replaying the intended New York text against a September 2026 cached response and an independent May 2026 Markdown capture at the same URL located an identical 781-character passage. A separate artifact preserves both source hashes and offset pairs. This repairs one proposal while leaving the original index intact.
- **Two missing texts.** Volume XIII includes the 2015 Western US conference. Volume XIV includes the 2016 New York conference. Exact chapter titles identify corresponding Vietnamese publications, each separately catalogued. Both records were skipped. The local PDF fetches failed, cached writing pages lacked the body and the [earlier recovery check](reconciliation.md) found no usable Vietnamese text. Keep the machine aid labeled. Do not substitute another lecture from a similar year or city.
- **Edition limits.** A shared work ID alone cannot establish edition equivalence. Archive metadata identifies a source URL, a download digest and the final retrieval URL where recorded. All 38 first proposals trace to Vietnamese captures made through an intermediary. An official address identifies the publisher's site. It does not attest that an intermediary preserved all formatting or that the current page is identical.

## How the candidates were located

1. Reopen the immutable [pilot](pilot-cases.md), original review and checksummed Vietnamese reading aid. Resolve the original passage by exact text and verify edition, work, source SHA-256, script and half-open Unicode offsets. Match the registry output ID to the archive plan, then verify the staged download against its digest. Keep the official address and any recorded intermediary distinct.
2. Use two independent signals for location. The first compares cached EmbeddingGemma 2 vectors for the original-language passage and Vietnamese children within that work. The second searches the Vietnamese reading aid against the whole Vietnamese text using weighted word, bigram and trigram matches. The aid supplies search cues only. Every proposed quotation is an exact contiguous slice of an existing document.
3. Align words in order near up to five lexical peaks and three vector hits. Permit gaps for natural changes in phrasing. Extend unmatched edges by at most eight words. Preserve punctuation, interior line breaks and partial sentences. Full-width PDF lines frequently cut across sentences, and many pilot chunks end mid-sentence. Line and chapter boundaries are unreliable cut points.
4. Rank spans by matching-word coverage plus 0.32 times cosine similarity for the closest indexed child. Record reverse rank, the nearest other region's margin and the neighboring source chunks' positions. Of 38 first proposals, 23 were reciprocal top-one child matches and 33 had both neighbors in nondecreasing order around the proposed child. Only 37 had a disjoint second span for computing a proposal margin. A missing margin is unknown. These counts describe retrieval behavior, not alignment accuracy.
5. Generate separate boundary variants for uncertain word edges using cached offline EmbeddingGemma 2 on four CPU threads. Compare clips with up to nine words removed or added against an interior anchor, the original-language edge and the reading-aid edge. Penalize displacement and retain only changes improving the penalized score. This produced 19 distinct variants without consulting judge output. Original candidate scores in this file describe the first cut. The offsets and edge shifts identify the new cut.

A second read of the 75 initial spans, one archive recovery and 19 revised cuts reproduced all 95 exact source slices and script checks. The 95 rows include alternatives for the same passages. Neighboring buffers are private diagnostics only and can contain mixed script. Exclude them from display and grading.

## Independent pair check

The [local verifier](../knowgraph/alignment_check.py) checks identity, script, registry and archive evidence again. For Vietnamese documents it also traces the same source URL to the isolated [acquisition archive](acquisition.md). An archive text match requires the full passage after Unicode NFC normalization and removal of whitespace. If the publisher URL leads to a contents page, check the archived links on that page. Require exactly one same-host chapter with the full text and a manifest record naming that contents page as its parent. A registry URL without a full match carries the weaker source label. Neither comparison rewrites the displayed text.

Nemo rejected both positive controls and was excluded. Qwen4 passed all six synthetic controls at four concurrent slots. The verifier sends only the original passage, the candidate and a batch token to the local model. It withholds malformed responses. A positive requires the same-passage decision and all five checks covering the start, end, completeness, absence of additions and fidelity. A partial or uncertain proposal can supply separately labeled context. A different passage cannot replace the reading aid. The small control set checks behavior and does not establish semantic accuracy.

## Reproduce locally

Use the private data home, existing vector batches and cached September and May source files. From the project checkout run the following to replay candidate creation and inspect current checks. The [synthetic tests](../tests/test_alignment.py) exercise clipping, paragraph breaks, reversed and absent evidence, ambiguity, scope, script and integrity checks.

```sh
umask 077
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false OMP_NUM_THREADS=4
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.alignment
"$py" -B -m knowgraph.alignment --edges
"$py" -B -m knowgraph.alignment_check
```

The private folder `$KNOWGRAPH_HOME/pilot/alignment/` contains immutable proposals. Replays reproduced the same SHA-256 prefixes for `candidates.json` (`d781629659f8`), `archive-candidates.json` (`ea674bcce505`) and `revisions.json` (`d261d9061ab0`). A changed input or output fails verification.

For an authorized local inference run, use `"$py" -B -m knowgraph.alignment_check --run --attempt N` with 0 for primary checks, 1 for the recovered archive and 2 for revised boundaries. Process them in that order and attempt later cuts only for unresolved cases. Count final unique rows separately from model attempts. No approval, production retrieval change or index update occurs through these commands.

## Outcome on 2026-12-22

The first 38 comparisons yielded 17 strict provisional matches, 18 partials, two invalid results and one different passage. The recovered New York excerpt passed. Of the 19 edge revisions, 14 were still eligible. Seven passed and seven remained partial. That gives 53 attempts and **25 provisional matches across 40 non-Vietnamese rows**. Retrying different cuts on the same model limits confidence in this rate.

The source-aware page shows 20 original Vietnamese passages and 25 matched Vietnamese excerpts as primary text. Fifteen passages keep the machine reading aid. Thirteen of those offer related text as optional context, including 12 partial judgments and one invalid result. The two missing publications have no context. None of the 60 rows has been human-certified through this exercise.

| Vietnamese evidence | Rows | Full archived text match | Registry URL only | Included chapter matches |
| --- | ---: | ---: | ---: | ---: |
| Original | 20 | 17 | 3 | 5 |
| Provisional match | 25 | 23 | 2 | 4 |
| Optional context | 13 | 13 | 0 | 4 |

The chapter column is a subset of archived matches. Of 53 full text matches, 52 trace to the publisher site and one original to Minghui. Five have only registry-level URL support. The 58 source records include 55 with an intermediary in their acquisition path. Check the source label on each passage before treating it as publication evidence.
