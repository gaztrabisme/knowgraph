# Open assumptions and checks

Owner • Project maintainer · Last reviewed 2026-12-21 · [Decisions](decisions.md) · [Plan](plan.md) · [Original designs](sources.md)

## Settled scope

The owner chose the three supported languages, official historical editions, no OCR, direct EmbeddingGemma 2, local Goose with oMLX, level 2 reflection and Dream. See the [decision record](decisions.md) for boundaries. These choices resolve scope. Coverage, quality and runtime behavior still need evidence.

## Open validation

Keep private questions, labels, transcripts and corrections in the study environment. Link only aggregate findings here. Each check opened on 2026-12-21.

| Milestone | Assumption | Who checks and when | Evidence needed or response if false |
| --- | --- | --- | --- |
| M1 | Official material is complete enough for study. | Source reviewer before treating new material as searchable | Reconcile URLs, edition, rights, hash, full bodies, format and language against the [archive audit](corpus.md). Report archived, indexed, excluded and unresolved counts separately. Keep uncertain sources out. |
| M1–M2 | Specific Chinese passages support the intended VI and EN editions. | Owner and bilingual reviewer before held-out scoring | Verify exact passage IDs and spans, including split passages. Preserve uncertainty. Shared section keys alone cannot establish alignment. |
| M2 | Hybrid search finds relevant evidence and ranking improves it. | Independent reviewer before accepting retrieval | Separate the [historical diagnostic](ranking.md) from the [15-question scorecard](baseline.md). Require ≥13 aligned top-three hits. Inspect subtle VI↔ZH misses separately. Investigate coverage, edition, alignment, retrieval and ranking before retesting. |
| M3 | Local generation stays private and responsive. | Implementer before private use | Tool-free Goose can complete a synthetic ACP exchange. Test outbound restrictions in new processes, including model imports. Record memory, model/configuration, cold and warm metrics. Require warm turn-2+ model TTFT below five seconds and measure verified display separately. |
| M3–M4 | Reflection feels useful without teaching or fabricated evidence. | Reader and independent reviewer after five CLI debriefs and again after ten sessions | Record voluntary interest in a sixth and ≥85% style consistency. Require zero displayed overreach and 100% verified citations. Stop immediately on a trust failure. A browser smoke test cannot establish these outcomes. |
| M4 | A broader automatic Gate B could safely permit more flexible wording. | Reviewer before any change to constrained rendering | For the proposed classifier, require ≥90% agreement on 30–50 independently labeled turns and latency under 150 ms. Inspect every false negative. Keep bounded questions until independently qualified. |
| M4 | A second pack remains isolated in realistic use. | Independent tester before reusable release | Verify the demo through stdio, duplicate labels, forbidden collections and mismatch handling. Repeat on an authorized real second pack. Require explicit alias review and owner certification for inferred links. |
| M5 | Dream improves recall without losing or misapplying changes. | Reviewer before unattended operation and after four full weeks | Replay duplicate and conflicting answers, stale proposals, interrupted publication and rejected edits. Require one resolution, preserved evidence and no unauthorized changes. Compare weekly misses and retries with week one. Keep manual consolidation if any check fails. |
