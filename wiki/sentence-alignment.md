# Sentence alignment

Owner • Project maintainer · 2026-12-22 · [Passage baseline](parallel-corpus.md) · [Sources](corpus.md) · [Resume point](active-work.md)

## Predeclared comparison

Recorded at 11:44 local before inspecting pilot outcomes or scoring the full matrix. Use the same original source units, approved separately recovered editions, fixed offline model, neighbor test and monotone matching procedure for both variants. Keep same-work and independently corroborated cross-work overlaps separate. No case labels, machine translations or pilot ratings enter segmentation, scoring or threshold selection. No output certifies equivalence.

1. Split exact source intervals at natural boundaries. Keep verse lines, headings, questions and answers distinguishable. Skip duplicate print copies for matching. Suppress standalone repeated text, headings, and fragments with fewer than two Han or six alphabetic non-Han characters.
2. The comparison uses the existing [direct and flanked window rules](parallel-corpus.md) unchanged on the new units. Require direct cosine at least 0.66 and at least one anchor at 0.69 per initial block. A later boundary window must reach pooled cosine 0.72 with reciprocal disjoint margins of 0.015 or better. Skip gaps and keep every individual edge supported.
3. The primary variant also requires each one-to-one link to reach 0.72, or 0.74 if isolated, and lie within 0.010 of both individual peaks. Drop windows that depended on a removed anchor. Report changed coverage separately. Keep this variant even if the comparison returns more links.
4. Permit cross-work comparisons only for a unique mapped chapter and a separately corroborated event date. Require one-to-one evidence of at least 0.76 with reciprocal margins of 0.025 and local sequence support. Label these possible partial overlaps across publications.
5. Apply prior independent rejection to every affected sentence block in both directions. In passage mode, intersections covering less than half the original non-whitespace characters, or lacking two Han or six non-Han letters, cannot fetch a full translation by default. Preserve exact offsets for explicit whole-unit navigation.
6. Independently audit structural integrity and sampled semantic risks. Keep diagnostic controls outside fitting and quarantine additional rejected blocks before release. Coverage tracks access to provisional evidence. It cannot measure translation precision or recall.

## Reviewed sentence view

The [offline sentence reader](sentence-reader.md) offers at least one provisional overlap for **53,709 of the 72,566 original passage requests (74.01%)**, up from 38,115 (52.52%) in the earlier [passage graph](parallel-corpus.md). A request means one original passage and one of the other two languages. The earlier graph remains available for the 1,771 requests unique to that view.

| Original direction | Requests | Earlier graph | Sentence view | Sentence only | Earlier only |
| --- | ---: | ---: | ---: | ---: | ---: |
| English → Vietnamese | 8,332 | 3,944 | 6,294 | 2,547 | 197 |
| English → Simplified Chinese | 8,332 | 6,257 | 7,092 | 1,100 | 265 |
| Vietnamese → English | 16,077 | 5,629 | 11,400 | 6,386 | 615 |
| Vietnamese → Simplified Chinese | 16,077 | 8,694 | 12,858 | 4,340 | 176 |
| Simplified Chinese → English | 11,874 | 7,123 | 8,264 | 1,479 | 338 |
| Simplified Chinese → Vietnamese | 11,874 | 6,468 | 7,801 | 1,513 | 180 |
| All directions | 72,566 | 38,115 | 53,709 | 17,365 | 1,771 |

Of those 53,709 requests, 53,260 use original same-work editions, 92 reach a separately recovered same-work edition and 357 compare distinct publications. The 2,531 extra Vietnamese source records contribute another 1,818 requests with evidence, yielding 55,527 across all 77,628 requests. Keep the original denominator for comparisons over time.

**Translation quality remains open.** On 24 provisional Vietnamese reference intervals, the [independent audit](sentence-audit.md) measured a rise in character recall from 42.92% to 61.09% and in character precision from 84.52% to 95.64%. The sentence view covered 13,085 of 21,418 reference characters and returned 597 additional characters. Twenty-two references had partial overlap, two had none, and none were wholly covered. This small diagnostic cannot establish general accuracy, faithful meaning or authority.

A separate blinded review flagged one English–Vietnamese pair as sharing only a topic. Both directions are withheld in the reader and default API. The required suppression file SHA-256 is `515396e1c54f091595a93af78ab4ab69591219370575d433e98ac4ce82cdeaca`. The released view has 211,370 directed links on 205,805 of 455,840 language slots for individual source units. There are 187,536 proposed, 18,269 partial, 223,922 uncertain, 25,977 missing and 136 withheld slots. Every displayed candidate is provisional.

## Source scope

The original predeclared comparison occupies the first 14 lines of this page. Its SHA-256 is `4f42b143a97dde90a1faaadea93fe557ba4f3356b83715f1bc20798d11696cca`. See the [independent audit](sentence-audit.md) for the character overlap gates and separate blinded checks. The sentence sidecar has no effect on the study retrieval index, the earlier passage database or pilot judgments.

- **Originals.** Start from all 36,283 original passage IDs. The 1,582 held back by the existing Simplified Chinese script check have no visible text or memberships. The remaining 34,701 IDs contribute 225,389 unique source intervals. The 4,573 sentence and line units inside proven extra print copies retain exact offsets with a layout exclusion. Recurring content outside those copies retains its individual identity.
- **Additional editions.** The [recovery builder](../knowgraph/edition_recovery.py) provides 39 originally absent Vietnamese editions in separate private files. These comprise 33 May Markdown extracts, one linked PDF and five separately identified anthology alternatives. Their 2,531 units double as individually addressable source records under `sentence_recovery`. Eleven held recovery cases have no source text in this add-on. Their absence remains visible in the recovery inventory. No recovered edition replaces a registry edition.
- **Combined.** Across 110 publication IDs, there are 38,814 passage records, 227,920 units and 254,227 passage intersections. Seven source editions have no script-eligible units. Of 52,558 clipped intersections, 26,109 cannot project an entire target by default. Memberships use half-open absolute Unicode character offsets in the named edition and source digest. Display order follows work, language and source offset.

The [segmenter](../knowgraph/sentence_align_units.py) unions overlapping eligible ranges and bridges whitespace only inside one chapter and layout class. It keeps the literal text and checks every source file against its digest. Document punctuation, closing quotation marks, English initials and common titles, decimal points, headings and dialogue starts are handled before splitting long fragments at 700 characters. Known verse publications preserve individual lines. Hard-wrapped prose and inline note numbers can span multiple lines. Two May glosses and five alternate poetry extracts have explicit verse structure. May and linked PDF title, signature and date lines with recorded structure are separated from the body. Extraction can still split an unusual abbreviation, interjection or damaged layout incorrectly.

The early Markdown and PDF boundary checks produced temporary embeddings. The final rule follows the recorded document structure because numeric references and parenthesized phrases also create line breaks. The discarded nine shards remain separate under `sentences/superseded/` and never enter matching. Original sentence caches and matching thresholds stayed unchanged.

## Scoring and safety

The pinned local EmbeddingGemma 2 revision is `914f7f89142e33e77833254d9c9b90c3cef7303b`. Collapse whitespace for embedding only, hash the document prompt, model revision and normalized input, and cache one vector for each distinct key in each source set. The original set used 213,360 inputs and the recovery set 2,471. Equal strings retain separate source IDs. The builder validates ID order, finite 768-dimensional vectors, normalization and the assembled fingerprint.

The [matcher](../knowgraph/sentence_align_match.py) compares every pair of present language editions independently. It allows differing chapter numbers and free skips, and discards bilingual blocks straddling chapter boundaries. Connected blocks can join up to three consecutive units on each side. Each published edge requires its own cosine and reciprocal margins. A shared neighbor or third language cannot create an edge. Suppression applies to the entire bilingual block and any flanked window requiring that block.

For five distinct Vietnamese publications, eight chapter comparisons also require a unique chapter, the pinned source item of the separately catalogued publication, and its exact event date in the first 2,400 characters of the English or Simplified Chinese chapter. Comparisons stay within those chapters. These results are labeled partial cross-work overlaps. The underlying works and editions remain distinct.

## Private replay

The [reader API](../knowgraph/sentence_align.py) uses `$KNOWGRAPH_HOME/sentences/` or `~/Documents/Study/knowgraph-data/sentences/`. Read the full source privately. Keep the database, vector shards, recovery files, reviewed pairs, and individual lookup results outside the repository. Local replay uses the existing private corpus, approved cached model, read-only passage release and separate recovery files.

```sh
umask 077
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export OMP_NUM_THREADS=4 VECLIB_MAXIMUM_THREADS=4 OPENBLAS_NUM_THREADS=4
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.edition_recovery
"$py" -B -m knowgraph.sentence_align_units
"$py" -B -m knowgraph.sentence_align_units --recovery
"$py" -B -m knowgraph.sentence_align --build
```

The embedding steps resume by exact shard identity. Rebuilding against an existing snapshot requires identical SQLite bytes. The ordinary API requires a matching snapshot and the pinned independently reviewed suppression file. The CLI option `--research` or explicit Python `release=False` opens the pre-review matrix for private diagnostics only. Prior passage exclusions remain active in both modes. The [synthetic tests](../tests/test_sentence_align.py) cover clipping, script safety, exact offsets, headings, footnotes, duplicate content, abstention, split links, cross-work gates, cache replay, stale releases and reciprocal suppression.

## Reproducibility and comparison before independent review

All 212 active shards were validated. On this host, the main embedding run took 1,218 seconds and the final additional source set took 31.5 seconds. These times exclude the earlier boundary checks. A CPU-only build from these cached vectors took 31.86 seconds, with a maximum resident set of 9.61 GB. The repeat took 33.91 seconds and reproduced the same 220,532,736 bytes. The SQLite SHA-256 is `6a10155bd14872b2f550c286b3ce319be10c4d4a40cd2956029c95a5ce55e3fe`. The ordered vector fingerprint is `08801acc9c98b48186543d38cb0dc2eb1101c693eb25cad2da0b5d7564a4ede8`.

The 95,605 English, 67,165 Vietnamese and 65,150 Simplified Chinese units give 455,840 possible directed requests. The earlier numeric thresholds on these same units returned 203,430 same-work slots and 208,998 directed links. The primary gate retained **203,133 same-work slots and 208,698 links**, withholding another 297 slots. Eight corroborated cross-publication comparisons added 2,674 directed links. Six sentence slots affected by the two earlier rejected passage pairs were already withheld. All 582 flanked windows retained direct pair evidence.

The pre-review matrix contained 187,538 proposed slots, 18,269 partial slots, 223,922 uncertain slots, 25,977 missing slots and 134 withheld slots. The most common abstention was weak evidence, accounting for 195,197 slots. Having one link from a passage does not establish that the full passage is translated.

For a like-for-like access comparison, check all 72,566 requests from the original 36,283 passage IDs. Count a request once if at least one visible source intersection has direct evidence in the requested language. Before review this yielded 53,711 requests, including 53,262 in original same-work editions, 92 with extra same-work Vietnamese editions and 357 cross-publication requests. The earlier release covered 38,115 requests. The two methods shared 36,344, while 17,367 were sentence-only and 1,771 were passage-only. These are distinct views. The sentence API never fills a gap automatically from the earlier graph.

## Looking up a passage or sentence

Use the [offline reader](sentence-reader.md) for inspection or these commands locally. Each lookup can display private text. To verify the edition origins and remaining gaps, see the [edition recovery notes](edition-recovery.md).

```sh
"$py" -B -m knowgraph.sentence_align --check
"$py" -B -m knowgraph.sentence_align --coverage
"$py" -B -m knowgraph.sentence_align --lookup "$PASSAGE_ID"
"$py" -B -m knowgraph.sentence_align --unit "$UNIT_ID"
```

In Python, `knowgraph.sentence_align.lookup(passage_id)` returns the exact source and its ordered units, or `None` for an unknown ID. Each unit includes its complete source interval, the literal `clip_text`, absolute `clip_start` and `clip_end`, and `clip_fraction` by non-whitespace characters. Both requested languages have a status and reason. The ordered targets correspond one-for-one to the direct evidence records, with pooled window evidence or a separately verified publication date when applicable. A withheld passage has no visible text and no units.

Select an entire unit explicitly with `lookup_unit(unit_id)`. The larger context can justify a candidate that its tiny source fragment cannot. Use `iter_records()` or `iter_units()` to stream all release records in order. Distinguish recovered records by `recovered`, `collection`, `provenance` and `url`. Every slot carries `certified=False`. Consult the actual editions for exact wording.
