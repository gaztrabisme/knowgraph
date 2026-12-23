# Project decisions and remaining proposals

Owner • Project maintainer · Last reviewed 2026-12-22 · [Plan](plan.md) · [Assumptions](assumptions.md) · [Original designs](sources.md)

## Adopted workspace choices

The owner’s current scope takes precedence over the three design snapshots. The implementation details below document engineering choices and their limits.

| Date | Context | Decision | Tradeoff |
| --- | --- | --- | --- |
| 2026-12-21 | The supplied designs use `wiki/` and `raw/` for private study (S §3). | Reserve this [wiki](index.md) for project records and keep the original design snapshots byte-identical. Store study data, models, metrics and personal history outside the checkout. Default to `~/Documents/Study/knowgraph-data`. | Private state requires its own backup and access controls. |
| 2026-12-21 | The promoted MCP requires worker isolation. | Prefer local MCP workers in checked linked worktrees. Limit any authorized remote delegation to code and synthetic fixtures. Exclude archives, real queries, personal state, secrets and host settings. Follow [agent instructions](../AGENTS.md). | Staging and independent verification cost time. Registration alone proves no successful run. |

## Product decisions

| Date | Context | Decision | Tradeoff |
| --- | --- | --- | --- |
| 2026-12-21 | M1 · Official editions can differ by date, format and language. | Target all official works and historical editions in Vietnamese, English and Simplified Chinese. Preserve provenance and variants. Exclude Traditional Chinese and practitioner commentary. Use no OCR. Separate acquired assets from verified, searchable passages. | Scans can remain visual references. Uncertain provenance or script keeps a passage out of chat. |
| 2026-12-21 | M1–M2 · The [existing search](corpus.md) omits supporting works. | Build separately with EmbeddingGemma 2 directly, 768 dimensions, lexical retrieval and collection-scoped vectors. Keep legacy Jina v5 data intact. Compare rerankers on frozen candidates within each experiment. | The [historical diagnostic](ranking.md) cannot measure the new index or prove alignment. |
| 2026-12-21 | M3 · Reader wants level 2 reflection. | Keep Goose ACP and local oMLX. Python verifies evidence and renders a question about exact Chinese words, their nuances or relationships in context. Never teach or adjudicate doctrine. Vietnamese is the default, English is available. | Constrained output narrows conversation. Review usefulness separately from zero tolerance for unsupported quotes and overreach. |
| 2026-12-21 | M3–M4 · S §5 reviews a draft after generation. | Check exact source identity and quotation at Gate A. Gate B permits only checked terms and fixed reflective forms. Buffer before display. Allow at most two retries, then use verified passages only or abstain. | Display latency includes verification. Same-section cards never establish translation equivalence. |
| 2026-12-21 | M4 · R §4 and S §4 use different retrieval names. | Use six collection-scoped, read-only MCP tools per S and D. Keep personal history off by default in MCP. The local browser and CLI share the same release path. Keep inferred graph links separate until the owner explicitly certifies them. | Compatibility with legacy tool names remains unproven. Clarification answers cannot certify edges or merge aliases. |
| 2026-12-21 | M5 · Both clarification channels need one history. | Keep Dream. Record private sessions and dated corrections, use one clarification ID across prompts and inbox, and start with manual consolidation. Keep protected memory, prompt and skill edits behind explicit diff approval. | Verify replay and interrupted writes before unattended use. Distinguish when an understanding applied from when the reader recorded it. |

## Browser and invitation decisions

Adopted 2026-12-22. The [browser](product-ui.md) now uses its own [ledger](product-backend.md) alongside the local notebook. Display verified passages before a checked follow-up and keep unverified model text off-screen. A reader chooses which reflections to save and may remove them. Recall is limited to their own workspace. The local owner retains review, history and consolidation controls. The CLI keeps its existing session flow.

The owner approved [invitation-only testing](access.md) with one shared published corpus and separate reader workspaces. Public access stays disabled pending provisioning and independent verification. With explicit current consent, the local project owner can inspect all tester data, including profiles, notes, feedback and saved reflections, for product improvement. This supersedes an earlier proposal to exclude reflections from administrative review. Explain Google sign-in, Cloudflare processing, local Mac inference and storage, administrator visibility, 30-day diagnostic retention, withdrawal and deletion before first use. Do not expose owner administration to remote sessions.

M9 keeps original passage boundaries by default. The [96 fixed probes](context-eval.md) distinguish the anticipated benefit on difficult legacy cuts from the decline on the 72 other cases. This is a retrieval comparison only. It does not certify language correspondence or estimate production relevance.

## Rejected Approaches

- **2026-12-21, retrieval.** Promoting `philosophy_b` wholesale would restore excluded works and ignore its failed [historical promotion checks](corpus.md). Section keys and vector similarity alone cannot certify corresponding translations.
- **2026-12-21, private study.** Streaming unreviewed prose, enabling agent tools for debriefs and sending personal data to remote workers would weaken the release and privacy boundaries. Keep the local provider path explicit.
- **2026-12-21, automation.** A Git branch sharing live database writes cannot isolate rejected changes. Require replayable publication and explicit review of protected changes.

## Remaining proposals

The [acceptance checks](baseline.md), reader trial, richer posture classifier and unattended Dream schedule require independent evidence. Building an interface or completing a synthetic test does not pass any reader gate. See [active work](active-work.md) and [log](log.md).
