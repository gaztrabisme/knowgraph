# Local Study Partner and knowgraph source catalog

Owner • Project maintainer · Last reviewed 2026-12-21 · [Index](index.md) · [Plan](plan.md) · [Decisions](decisions.md)

## Snapshot of 2026-12-21

The owner supplied these three files from `~/Downloads/`. Links open the byte-for-byte local copies. Both texts date themselves 2026-12-21 and identify version 1.1. The roadmap calls itself locked. The SVG has no visible revision date. These are design claims and targets, with no evidence here of implementation, approvals for operations or measured performance.

| Key | Preserved file | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| R | [study_partner_product_roadmap.md](raw/2026-12-21/study_partner_product_roadmap.md) | 16,115 | `7c47a65f2c42d9386a9548e31a99fdc1550cbd43bc2f16b95a779b51e984bc7d` |
| S | [study_partner_v1_spec.md](raw/2026-12-21/study_partner_v1_spec.md) | 16,185 | `485439ff09161c7476976b9d30db26e8a5bea9333bcf58ed3fef0bc6513a32f8` |
| D | [study_partner_knowgraph_architecture.svg](raw/2026-12-21/study_partner_knowgraph_architecture.svg) | 19,898 | `8a34b676e7704918d2debfc1599ea04164b79843f7b9b2c3abbbdf6fa6c85fff` |

Verify the [checksum manifest](../SHA256SUMS) from the project root with `shasum -a 256 -c SHA256SUMS`. For a revision, preserve a new dated snapshot, record its checksum and update the topic map and affected decisions. Keep older snapshots intact.

## Topic map

Locators point to sections and one-based lines of the dated originals. Search across the texts and this diagram description with e.g. `rg -n 'open_clarifications' wiki/raw/2026-12-21/*.md wiki/sources.md`.

| Question | Roadmap R | Specification S |
| --- | --- | --- |
| Who studies and what must stay private, verbatim and non-teaching? | §1 L9–23, §2 feature audit L25–47 | §1 L10–43, §5 L133–157 |
| How do ZH, VI and EN passages align? Which models and settings need checks? | §4 Stage 0 L68–84 | §1 cache L28–43, §2 embeddings L65–71, §3 schema L83–95, §7 unknowns L177–180 |
| Can five CLI debriefs earn a sixth? | §4 Stage 1 L86–103 | §1 Goose L28–43, §5B quote and posture checks L143–149 |
| When does the second collection prove reuse? | §4 Stage 2 L105–123 | §2 package L45–71, §3 memory L73–116, §4 tools L118–131 |
| How do chat and inbox handle the same answer twice? | §3 L49–62 | §3 queue L83–95, §5A channels L137–142 |
| What can Dream change and who approves it? | §4 Stage 3 L125–142 | §3 layout L96–116, §5C interface L151–157, §6 cycle L159–175 |

## Searchable reading of D

The SVG describes an all-local Mac M3 target. The arrows below follow its twelve connectors (L184–241). Names such as `wiki/` and `raw/` here refer to the future study application. This project wiki holds design records.

| Path | Direction and purpose |
| --- | --- |
| Live, slate | Loopback web UI ↔ FastAPI proxy via SSE/WS. Proxy ↔ Goose via ACP. Goose → oMLX for local inference via an OpenAI-compatible API. Goose ↔ knowgraph via MCP. |
| Checks, amber | Proxy → knowgraph for Gate A verbatim matching against DuckDB and Method 1 question lookup. Proxy → oMLX for Gate B non-teaching classification and routing via `/v1/systemone`. |
| Sync, teal | Read-only `raw/` → knowgraph at ingest. Git study wiki → knowgraph through deterministic `sync.py`. Harness `partner-memory.md` → Goose via MOIM live reload. |
| Idle, violet | New `sessions/*.md` → Dream. Dream → wiki and harness on a branch. Dream ↔ knowgraph for gap refresh and inbox retraction. |

- **Live components (L43–84)**. The UI shows expandable ZH/VI/EN quotes, a collapsed Open Questions inbox (Method 2), Dream diffs and an optional wiki/graph panel. Method 1 inserts relevant questions after a static prefix. Goose disables developer, memory and tool-pair summarization. The proxy caps retries at two.
- **Inference and retrieval (L85–140)**. oMLX hosts Qwen4, NemoChonk and local d1 candidates. The drawing names EmbeddingGemma 2, BGE/Ettin and optional Jina v5. Embedded Qdrant separates `primary_corpus`, `personal_wiki` and the `open_clarifications` index. Collection and `aligned_group_id` scope retrieval. DuckDB separates immutable SKOS evidence from dated `understanding_states`, distinguishes `AI_INFERRED` from `CERTIFIED` and prohibits silent merges.
- **Reusable surface (L109–140)**. Packs are `study_partner`, `litgraph_papers` and `eng_books`. The six tools are `search` (includes `check_answerable`), `read_chunk`, `get_chapter`, `subgraph_around`, `evidence_for` and `find_gaps`.
- **Persistence (L141–183)**. Zhuan Falun and supporting texts remain read-only. Debriefs and retries are append-only. Concept pages anchor to Chinese and retain an evolution log. Idle launchd work uses a dated branch and offline checks. Verified wiki, graph and retraction updates may merge automatically. Partner memory, prompts and skills require approval. Micro-skills need evidence across at least three sessions.
- **Footer targets (L242–259)**. Fail closed on grounding or posture errors. Keep warm turn-2+ time to first token below five seconds with a stable prefix and RAM/SSD KV cache. Feed gaps through both clarification methods to a certified edge.

## Cross-source observations on 2026-12-21

These differences need interpretation in the [plan](plan.md) and [decision record](decisions.md).

- R §4 uses `search_philosophy` for the existing CLI path and `find_study_leads` for MVP gaps. S §4 and D use `search` and `find_gaps` for the unified surface.
- S §1 draws proxy → sessions and Dream → sessions. D omits the transcript writer and draws sessions → Dream. S §6 describes reading new sessions. D also shows the proxy's direct lookup and the wiki sync omitted from the Mermaid sketch.
- D's footer ends in a certified edge. S §§3 and 6 describe resolving a question but leave the authority to certify an edge unclear. A personal answer alone does not establish primary-text evidence.

## Public copy

Two phrases describing the reader in the product roadmap were reworded before publication on 2026-12-23. The checksum and size above describe this public copy. The unmodified original is kept privately outside the repository. The other two snapshots are unchanged.
