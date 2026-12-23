# Local Study Partner delivery plan

Owner • Project maintainer · Last reviewed 2026-12-22 · [Index](index.md) · [Decisions](decisions.md) · [Validation](assumptions.md)

A reader returning from *Zhuan Falun* wants to explore a passage privately in Vietnamese or English, check the Simplified Chinese wording and draw their own conclusions. The partner may ask how two words relate or what nuance a reader hears in context. It must never pronounce a doctrinal meaning.

For example, a Vietnamese query might retrieve the right paragraph and a similar Chinese paragraph from the same lecture. That counts as a miss for alignment. The partner may display separately verified passages under a clear same-section warning. It must withhold the claimed correspondence.

The owner approved the scope documented in [decisions](decisions.md). M1–M5 organize implementation. The original [roadmap R, specification S and diagram D](sources.md) supply targets and trial windows. Development can overlap while acceptance remains sequential. See [active work](active-work.md) and [log](log.md) for actual status. No synthetic result can stand in for a reader trial. Keep study material, private transcripts, labels and runtime memory outside this engineering workspace.

## M1 • Archive official editions and establish the index

Stage 0 · Days 1–3 target · R §4, S §§1–3 and 7

1. **Reconcile sources.** The [prior audit](corpus.md) found that default search covers the main work alone. Check local May and September material, the 34 Vietnamese recovery candidates and official sources by URL, edition and content hash. Include historical editions across Vietnamese, English and Simplified Chinese. Exclude Traditional Chinese, practitioner commentary and OCR. Distinguish downloaded files, visual references, indexed passages and unresolved gaps.
2. **Build separately.** Leave `philosophy` and the unpromoted `philosophy_b` unchanged. Store full text, script, revision and exact spans in DuckDB. Build lexical and 768-dimensional EmbeddingGemma 2 indexes directly in the new scope. Retain explicit retrieval mode when only lexical or main-work vectors are available.
3. **Verify evidence.** Source reviewers check complete bodies and passage identity with `read_chunk` and `get_chapter`. Preserve edition differences. Only confirmed bilingual passage groups qualify as aligned references. Quarantine unresolved spans and revisit extraction before scoring.

## M2 • Measure retrieval and ranking

Stage 0 · Before retrieval acceptance · [Historical diagnostic](ranking.md) · [Scorecard](baseline.md)

An independent reviewer freezes candidates, configuration, order and reference labels for each comparison. The legacy Jina diagnostic used a pool of 40 for top five. Keep it distinct from the new Gemma experiment. Compare fusion order, existing routing, BGE and explicit language routing with fixed candidates. Investigate model changes separately. A public or machine-generated development case is never a private held-out case.

Freeze ten genuine Vietnamese and five English questions privately, including five subtle cases and verified Chinese anchor IDs. Compare the original main-text baseline with the expanded scope. Require ≥13/15 correct top-three hits with verified anchors. At 12/15 or below, identify coverage, ranking, retrieval and edition misses before rerunning. Two subtle misses exceed 20% and trigger a separate Jina comparison under the baseline rule. Report unavailable works and unverified alignment as misses.

## M3 • Earn a sixth debrief

Stage 1 · Weeks 1–2 target · R §§1 and 4, S §5B

Use the [local CLI](partner.md) first. Keep Goose over stdio, a local oMLX model and Python verification. No model tools or cloud fallback. Gate A re-reads exact cited evidence. Gate B limits each response to checked Chinese terms and an open, non-teaching question. Buffer before display. After at most two retries show only verified evidence or abstain. Plant a forged quote, an incorrect edition, unrelated searches and a personal note disguised as evidence. Capture output privately and repeat after provider or prompt changes.

Measure cold and warm behavior, outbound requests, peak memory and verified display latency separately from model TTFT. Require turn-2+ TTFT below five seconds and zero cloud calls. Missing measurements block acceptance. The reader tries five 10–15 minute sessions. Require 100% verified quotes, zero doctrinal instruction and no broken calls or compaction loops over 15+ turns. Separately require ≥85% conversational style consistency. Stop on any trust violation. If the reader declines a sixth debrief, revise the conversation before extending the interface.

## M4 • Check recall and reuse

Stage 2 · Weeks 3–5 target · R §4, S §§2–5, D live path

Exercise the same release gates in loopback FastAPI chat. Through six collection-scoped MCP tools, test a second pack without core changes or cross-collection leakage. Keep inferred links distinct until owner certification. Review aliases explicitly. If leads are noisy, restrict suggestions to co-occurrence and canonical Chinese terms. Qualify any future d1 classifier on 30–50 labeled turns with ≥90% agreement and latency under 150 ms before considering broader output.

Over ten debriefs in two weeks, revisit at least three concepts and recover dated personal reflections alongside verified passages. Check that valid and recorded times preserve the earlier view after a correction. Reject any conflation of personal history and primary evidence.

## M5 • Test whether Dream reduces friction

Stage 3 · Weeks 6–8 build target · R §§3–4, S §6, D idle path

Begin with manual consolidation. Reuse one clarification ID in prompts and inbox. Test both answers before resolution, replay after interruption and stale entries. Require retained evidence, one resolution and no duplicate effect. Verify staged wiki publication, graph synchronization and recovery. Require reader approval for memory, prompts and skills, with three confirming sessions for micro-skills. Rejected edits leave protected state unchanged.

Before idle automation, verify isolation, failure reporting and power conditions. Observe four full weeks, extending beyond week eight if necessary. Compare weekly retried turns per turn and misses per retrieval, approval rates and resolutions by channel. Require both error rates to decline, review under 30 seconds and no trust regressions. Otherwise continue manually. Verify standalone installation and dependency terms before release.

## Follow-on milestones

The [evaluation protocol](evaluation.md) and [calibration](calibration-audit.md) remain distinct from genuine reader trials. Verify exclusion of exposed diagnostic and calibration intervals before any 300-case sampling. The English–Vietnamese review remains voluntary. Pending disagreements and translation boundaries require human review before certification.

For the [browser](product-ui.md), exercise a full conversation, correction, passage comparison, saved reflection, recall and deletion on the Mac. Compare time to a first verified passage separately from time to a checked reflective prompt. Keep early citations readable during the model request. Inspect feedback for repeatable issues before changing code. An individual approval cannot train a model or publish a shared interpretation.

Keep [remote testing](access.md) disabled until a controlled hostname, access policy and authenticated tunnel are configured and verified. Before inviting readers, exercise sign-in, explicit consent, logout, revocation, data deletion, role changes and isolation with independent real accounts. Block rollout on any cross-reader disclosure. Verify that a user can read the full notice on the intended phone and that sharing with the local owner ends upon withdrawal.

For M9, retain the original profile as the default and keep structure and contextual profiles selectable. The [paired source probes](context-eval.md) succeeded more often at difficult boundaries but missed ordinary passages. Inspect losses in English and Vietnamese. Require gains on independently phrased, unseen cases and acceptable excess context and latency before reconsidering promotion.
