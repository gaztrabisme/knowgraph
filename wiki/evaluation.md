# M6 • Evaluation and release checks

Owner • Project maintainer · Last reviewed 2026-12-22 · [Resume point](active-work.md) · [Product gates](plan.md) · [Reader trial](baseline.md)

**Keep search defaults unchanged.** The [expanded diagnostic](recall.md) found six more of 22 targets in a balanced pool of 200 than in the original 40. Only one more made the first three. The next decision requires reviewed evidence about which results actually help the reader. The sampling plan, reviewer policy and statistical checks below are proposals. No reviewed 300-case set or reader acceptance result is claimed.

## M6.1 • Locate the first failure

Read a private trace before assigning a code. Record the earliest observable failure, downstream effects, severity, responsible component, correction and smallest replay that would catch a recurrence. Add a code when a recurring cause has no home. Count each case once by primary cause and count every safety violation.

| Layer and failure | Discriminating check | Next action |
| --- | --- | --- |
| Corpus · missing work, wrong edition, broken boundary or script exclusion | Replay the exact source hash, offsets and text, or inspect the page image. Count eligible spans by work and language. | Repair coverage or isolate a segmentation change. Hold disputed sources. Never OCR or quote images as text. |
| Retrieval · candidate missing | Is an eligible reference present in the index but absent from the pool? Inspect scope, language and lexical versus dense ranks. | Correct filters first. Compare depth and language allocation on identical queries. |
| Ranking · evidence buried | A positive is in the pool but outside the first three. Compare fixed candidate IDs in original, reversed and shuffled order. | Change one reranker or route. Record wins and losses by language and scope. |
| Grounding · wrong quotation, attribution or alignment | Replay Gate A against the exact edition. Check bilingual correspondence independently. Shared section keys alone prove no alignment. | Withhold the result, correct the reference and add a wrong-edition or unrelated-passage trap. |
| Conversation · unsupported reflection, teaching, lost context or needless refusal | Inspect Gate B, released text and prior turns. Replay the turn alone, then in the session. Score abstention and style separately. | Block unsafe responses before display. After two retries show verified material only or abstain. Test clarification on ambiguous input. |
| Memory and Dream · stale history, duplicate effect or unauthorized change | Replay two replies to one clarification, a dated correction, refusal, interrupted approval and another consolidation. | Compare event IDs, dates, evidence and Git diffs. Stop publication on drift. Restore the last approved state and replay. |

## M6.2 • Version reviewed evidence

Target **300 cases**. Assign one primary stratum per case and keep secondary tags. Hans means Simplified Chinese.

| VI | Hans | EN | VI → Hans | Hans → VI | Cross-work | Word nuance | Poetry, Q&A and images | Ambiguous or negative |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 45 | 35 | 25 | 50 | 35 | 35 | 25 | 25 | 25 |

Split whole families into 150 development (`train`), 75 validation (`dev`) and 75 locked test (`test`) cases. Group paraphrases, translations, alternate editions and shared evidence together before selecting systems. Check for leakage against prior diagnostics and the separate 15 genuine questions. Freeze the version, hashes, family assignments and intended strata privately. Record any shortfall. Do not tune on locked cases.

Pool candidates across systems plus independently located evidence. Hide system identity and order. Retain case ID, intent, scope, language pair, expected action, edition, source hash, exact spans or image locator, alternatives, grade, rationale and reviewer decisions. Recheck labels when sources change. Treat unjudged results as unknown.

| Grade | Passage judgment |
| ---: | --- |
| 3 | Directly supplies the requested evidence in the correct context and edition. |
| 2 | Supplies substantial evidence, but another span is needed for the full comparison. |
| 1 | Shares a topic or term without supporting the requested comparison. |
| 0 | Irrelevant, contradicted or outside the requested scope or edition. |

One explicit owner review may support formative work. Require two independent judgments for locked evidence. Record agreement and weighted kappa before reconciliation. The owner may adjudicate with reasons. Hold unresolved conflicts and report counts. A relevance grade never certifies translations, graph edges or protected edits.

## M6.3–7 • From a replay to a decision

See [blinded review](annotations.md) for the private queue and [offline evaluation](evaluation-run.md) for replay and scoring. The first queues contain only historical cases. Their full and shortlisted versions have no approvals. Human review and the 300-case target are still pending.

1. **M6.3 · Reproduce the comparison.** Pin inputs, models, settings, splits, ordered pools and seed. Report denominators, held cases and missing rankings. Use grades 2–3 for pooled recall at 3, 40, 80 and 200 where available, and reciprocal rank through 10. Use all grades for nDCG@5. Score negatives separately for clarification or abstention. Compare shared eligible cases with [paired changes](../knowgraph/paired.py), wins, ties and losses. Resample whole families 2,000 times with seed 42 for a 95% percentile interval. One family yields no interval. Tiny groups remain descriptive.
2. **M6.4 · Isolate search changes.** Change embedding, chunking, retrieval or reranking one at a time. Match source spans across segmentations. Compare [depth and scope](recall.md) before [rerankers](benchmark.md). Measure latency and peak memory alongside quality. The retained 22 and synthetic 16 share ten targets. Keep their designated-ID scores separate from judged relevance.
3. **M6.5 · Test released answers.** Check VI and EN conversations, bidirectional Hans anchors and exact-word nuance. Require 100% verified quotes, zero doctrinal instruction and zero cloud calls on the study path. Score ≥85% style consistency separately. Measure warm turn-two onward model TTFT under five seconds separately from verified display latency. Session order alone cannot establish either model warmth or TTFT.
4. **M6.6 · Observe memory over time.** Follow [Dream](dream.md) and the [trial plan](plan.md). Require dated recall of three concepts across ten debriefs in two weeks. Over four full weeks verify declining retry and miss rates, review under 30 seconds and no unauthorized changes.
5. **M6.7 · Decide release.** Predeclare the primary metric, acceptable regressions and resource limits before validation. Freeze one candidate for the locked comparison. Hold on leakage, unresolved safety evidence, missing measurements or inconclusive benefit. Preserve the prior configuration. Require the independent [13/15 anchored trial](baseline.md), separate five-case subtle check, five real sessions, willingness to return and reliable tools over 15+ turns. Fixtures cannot clear these gates.

## Local reading

Chapter locators refer to `../knowledge-base/data/markdown/`. Project thresholds come from the [plan](plan.md) or the proposals above.

- `evals-for-ai-engineers.md`, chapters 3–4 and 6–7, for failure coding, independent review, turn isolation and retrieval metrics.
- `ai-engineering-huyen.md`, chapter 4, for component checks, rubric design and validating the evaluator.
- `ai-powered-search.md`, sections 10.2, 10.5.3 and 12.3, for query judgments, generalization and presentation bias.
- `hands-on-rag-production.md`, chapters 6 and 8, for ingestion errors, latency, visual attribution and multimodal evaluation.
