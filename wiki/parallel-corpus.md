# Multilingual passage alignment

Owner • Project maintainer · Measured 2026-12-22 · [Reader](parallel-reader.md) · [Independent audit](parallel-audit.md) · [Corpus](corpus.md) · [Resume point](active-work.md)

**All 36,283 source passages have a recorded outcome in each of the other two languages.** The released snapshot offers direct candidates for **38,115 of 72,566 slots (52.5%)** across 106 works. These are possible overlaps in meaning. No link certifies translation fidelity. Read the cited source in context before relying on any comparison.

## Release inventory

| Outcome | Language slots | Interpretation |
| --- | ---: | --- |
| Proposed | 20,960 | One passage on each side with a direct score and sequence support or a large reciprocal margin |
| Partial | 17,155 | Boundaries or segmentation differ. One to three direct neighbors may cover part of the source. |
| Uncertain | 28,615 | 27,060 lack strong enough evidence, 1,478 are surplus print occurrences and 77 conflict with reading order |
| Withheld | 3,177 | 3,164 source script exclusions, nine unavailable due to target script and four suppressed by the independent check |
| Missing | 2,659 | No included target edition under the same work ID |

A slot counts one source passage and one requested language. It can have multiple direct neighbors. **44,444 directed links** represent 22,222 reciprocal pairs after suppression. The [reader](parallel-reader.md) presents only the explicitly supported targets of the chosen passage.

| Source | Requested edition | Source passages | Initial linked slots | Released linked slots |
| --- | --- | ---: | ---: | ---: |
| English | Vietnamese | 8,332 | 3,942 | 3,944 |
| English | Simplified Chinese | 8,332 | 5,840 | 6,257 |
| Vietnamese | English | 16,077 | 5,558 | 5,629 |
| Vietnamese | Simplified Chinese | 16,077 | 7,640 | 8,694 |
| Simplified Chinese | English | 11,874 | 6,595 | 7,123 |
| Simplified Chinese | Vietnamese | 11,874 | 5,780 | 6,468 |

The main remaining gap is Vietnamese to English. The first pass withheld a proposal on 10,359 such slots for weak evidence. The Vietnamese index has nearly twice as many passages as English, and neighboring boundaries often differ. The initial Zhuan Falun alignment left 8,132 of 9,208 slots uncertain. Layout handling and the second pass reduced this to 5,744 before the independent review. These figures measure coverage. They cannot establish recall or correctness.

## How links are proposed

The [builder](../knowgraph/parallel_corpus.py) verifies the pinned registry, then replays all rows, including exact source text, SHA-256, edition, chapter and half-open Unicode offsets, against the read-only study index. It verifies vector identity and uses local normalized EmbeddingGemma 2 batches. Work IDs must match. Within a work, compare each pair of languages independently in reading order. Chapter numbering can vary across editions.

1. **Find direct evidence.** Compute cosines in both directions and round to six decimal places. A cell needs cosine at least 0.66, no more than 0.036 below either local maximum and margins of at least −0.012 against competitors outside the immediate three-position neighborhood. If no outside competitor exists, the comparison uses zero. Exact repeats within an edition are excluded from support unless resolved by the narrow print-layout rule below.
2. **Choose anchors.** Require cosine at least 0.69, both external margins at least 0.003 and both peak deficits at most 0.016. Require another strong cell one or two steps earlier or later on both sides, or margins of at least 0.025 in both directions. Neighbor scores of 0, 0.5 and 1 indicate how many sides support the local ordering.
3. **Allow different boundaries.** Candidate blocks have one to three consecutive members per side. Require at least one anchor, both outer corners and connected direct evidence covering every member. The block score counts the strongest evidence for each member and penalizes extra members. A maximum-weight monotone chain chooses nonoverlapping blocks and permits skipped text. Many-to-many blocks retain only supported pairs. A connection through a third passage alone creates no link.
4. **Keep source checks separate.** Withhold original text when OpenCC would change its script. Record every blocked or absent slot explicitly. No acquisition candidates or converted text enter this index. The builder uses neither pilot labels nor the proposed 300-case study.

## Controlled comparisons

All four research snapshots used the same source records, vector batches and direct score floor. Each full rebuild reproduced identical bytes locally. These counts precede quarantine.

| Run | Linked slots | Uncertain | Directed links | Largest navigation group | SQLite SHA-256 prefix |
| --- | ---: | ---: | ---: | ---: | --- |
| Baseline | 35,355 | 31,379 | 40,874 | 22 | `5a45f0beb7a3` |
| Layout only | 37,715 | 29,019 | 43,640 | 22 | `75eaeded2428` |
| Windows only | 35,736 | 30,998 | 41,634 | 22 | `695d3718da6e` |
| Combined | 38,119 | 28,615 | 44,448 | 22 | `ea095345434f` |

**Layout.** The [print check](../knowgraph/parallel_windows.py) applies only to the pinned Simplified Chinese four-up Zhuan Falun edition. It requires identical text within the same chapter two to four child rows apart, inside a repeated run of at least 350 characters and three lines reaching within nine characters of the displacement. All 807 exact duplicate pairs met this condition. The shortest repeated run contained 391 characters. Score the first occurrence and keep the second ID with its own original offsets. Of the 807 surplus occurrences, 739 were otherwise eligible and 68 already failed the script gate. No general deduplication rule is applied to recurring poetry, questions or answers.

**Anchored windows.** The second pass examines gaps bounded by two surviving blocks. It can also extend a middle block into unused neighboring text if the anchors on both sides remain. Build normalized sums for contiguous one-to-three-passage spans within a single chapter. Require pooled cosine at least 0.72, both margins at least 0.015 over disjoint windows and a deficit no greater than 0.015 against overlapping alternatives. Extensions must improve the original pooled score by at least 0.003. Each emitted link still requires a direct cosine of at least 0.66 within 0.055 of both individual peaks. The stronger window checks substitute for the first pass's individual margin requirement. The 359 combined window blocks added 404 linked slots over layout alone. They remain partial.

**Navigation.** Group IDs derive deterministically from the connected source IDs after suppression. The release has 17,527 groups including singletons. Ninety-one contain more than ten passages. The largest contains 22 and some span three chapters in one language. Chains can join related neighborhoods that do not share meaning throughout. Use groups only for navigation and inspect direct slots for evidence.

## Independent review and exclusions

The [audit](parallel-audit.md) flagged two different-content pairs in extreme samples. The release removes both reciprocal blocks, with no change to the research snapshots. Dependent windows would also be suppressed if either flanking block were removed. The selected SQLite SHA-256 is `ea095345434f477cc17ff6d41607ad191691358dd2cd38239acfa4eb2e148850`. The required quarantine SHA-256 is `6c1d748811eb7c5e82186615d631e442c9e0d17d2665e2830f57edf31aa22c87`. The default reader checks both and the current inputs. A missing or stale snapshot fails closed.

The [cross-work inventory](../knowgraph/parallel_aliases.py) records 24 chapter-to-publication title leads for 13 separately listed Vietnamese writings in `alignment/alias-candidates.json`. Twenty-three point to skipped entries. One has an included Vietnamese source. Work and edition differences remain open for review. These leads make no passage links and never fill a missing slot.

## Local replay

The default data home is `~/Documents/Study/knowgraph-data`. Keep all snapshots and evidence outside Git. The [regression tests](../tests/test_parallel_corpus.py) cover direct versus indirect evidence, repeat handling, window boundaries, crossing paths, stale sources and reciprocal suppression.

```sh
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.parallel_corpus --check
"$py" -B -m knowgraph.parallel_corpus --lookup "$PASSAGE_ID"
```

In Python use `knowgraph.parallel_corpus.lookup(passage_id)` for one record or `iter_records()` for a validated ordered snapshot. Unknown IDs return `None`. The two slots include targets in reading order, direct evidence, status, reason and `certified=False`. Withheld source text is `None`. Review this output privately.

For explicit offline research replay, the commands below recompute each unfiltered snapshot and compare bytes without overwriting established output. The baseline stays in `alignment/` and variants live in named subdirectories. The selected release reads `alignment/combined/parallel.sqlite` together with `alignment/audit/quarantine.json`.

```sh
umask 077
export OMP_NUM_THREADS=4 VECLIB_MAXIMUM_THREADS=4 OPENBLAS_NUM_THREADS=4
for variant in baseline layout windows combined
do
  "$py" -B -m knowgraph.parallel_corpus --research --variant "$variant" --build
  "$py" -B -m knowgraph.parallel_corpus --research --variant "$variant" --check
done
"$py" -B -m knowgraph.parallel_aliases
```
