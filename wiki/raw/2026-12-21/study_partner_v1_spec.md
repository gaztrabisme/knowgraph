# Local Study Partner & `knowgraph` — v1 Technical & Architecture Specification

**Status:** v1.1 (Synced with `study-partner-product-roadmap.md`)  
**Date:** December 21, 2026  
**Runtime Target:** 100% Local on Apple Silicon (Mac M3, oMLX serving Qwen4, NemoChonk, and local `d1` decision model)  
**Core Stack:** Goose (`goose serve` over ACP) + Thin Python FastAPI Proxy & Boundary Gate + Unified `knowgraph` MCP (Embedded Qdrant + DuckDB) + Git-Backed Markdown Wiki

---

## 1. System Architecture Overview

Your entire existing stack (`knowledge-base`, `litgraph`, DuckDB, `uv`) is Python. Goose acts as a compiled Rust agent engine (`goose serve` over ACP) behind a thin Python FastAPI layer. This keeps the custom web UI, fail-closed Boundary Gate, runtime clarification injection, and unified `knowgraph` engine cleanly in Python—with zero lock-in to Goose internals.

```mermaid
flowchart TD
    UI["Local Web UI (127.0.0.1): Chat + Collapsed Questions Inbox + Optional Wiki/Graph Panel"] <--> Proxy["Python FastAPI ACP Proxy: Fail-Closed Gate A/B + Runtime Clarification Injection"]
    Proxy <--> Goose["goose serve (Rust ACP Backend)"]
    Goose <--> OMLX["Local oMLX Server: Qwen4 / NemoChonk + /v1/systemone (d1) + /v1/rerank"]
    Proxy -.->|"Gate B + Clarification Routing (/v1/systemone)"| OMLX
    Goose <--> KG["Unified knowgraph MCP Server (Qdrant + DuckDB)"]
    Proxy --> Sessions["sessions/YYYY-MM-DD-HHMM.md"]
    Dream["Idle launchd Dream Job (goose run --recipe dream.yaml)"] --> Sessions
    Dream --> Wiki["Git Repo: wiki/ + harness/ + prompts/"]
    Dream --> KG
    Wiki -.->|"GOOSE_MOIM_MESSAGE_FILE (live-reloaded)"| Goose
```

### Mandatory Goose & oMLX KV-Cache Configuration

On Apple Silicon, local performance depends on protecting oMLX's Hot RAM / Cold SSD prefix cache (keeping turn-2+ TTFT under 5 seconds) and avoiding known local Qwen / Goose regressions:

| Setting | Required Value | Rationale |
| :--- | :--- | :--- |
| **Provider Config** | Declarative custom JSON (`engine: "openai"`, oMLX `http://localhost:8000/v1`) with explicit `context_limit` | Prevents generic OpenAI provider context-window misdetection ([Issue #13849](https://github.com/aaif-goose/goose/issues/13849)). |
| **Output Token Cap** | Explicit `GOOSE_MAX_TOKENS` in `config.yaml` | Prevents premature auto-compaction failures ([Issue #13369](https://github.com/aaif-goose/goose/issues/13369)). |
| **Tool-Pair Summarization** | `GOOSE_TOOL_PAIR_SUMMARIZATION=OFF` | Rewriting old tool outputs invalidates the downstream KV prefix (+18%–46% cost/prefill penalty in [Issue #11764](https://github.com/aaif-goose/goose/issues/11764)). |
| **Prefix Stability** | Static system prompt + deterministic ≤ 6-tool list at token 0; zero timestamps/counters in system prompt | Guarantees byte-identical prefix hits on oMLX tiered KV cache. Inject dynamic runtime clarifications *after* the static prefix. |
| **Default Extensions** | Disable built-in `developer` (11 tools) and `memory` extensions | Keeps active MCP tools ≤ 6 (prevents local Qwen XML tool-call fallback, [Issue #6883](https://github.com/aaif-goose/goose/issues/6883)) and prevents flat-file prompt bloat. |
| **Tool Output Trimming** | Enable oMLX per-model tool-result trimming at ingestion (optional `Affine8`/`Affine4` KV compression if RAM is tight) | Keeps conversation history append-only so KV cache stays intact. |
| **Partner Memory Injection** | `GOOSE_MOIM_MESSAGE_FILE=harness/partner-memory.md` | Re-read every turn without restarting Goose; capped under ~150 lines. |
| **Network Security** | Bind `goose serve` and FastAPI strictly to `127.0.0.1` with `GOOSE_SERVER__SECRET_KEY` | Keeps personal reflections strictly local. |

---

## 2. Unified `knowgraph` Package & Domain Pack Layout

Starting in Stage 2 (MVP), `knowledge-base` and `litgraph` merge into a single reusable, domain-agnostic Python (`uv`) package exposing one MCP server scoped by `collection`:

```text
knowgraph/
├── core/
│   ├── store.py          # Unified facade: embedded Qdrant (vectors/filters) + DuckDB (full text + graph)
│   ├── embedders.py      # Pluggable: EmbeddingGemma 2 (default) + jina-embeddings-v5-text-small
│   ├── rerankers.py      # Pluggable per collection: BGE multilingual, Ettin, or none
│   ├── graph.py          # SKOS concepts, cosine merge, Leiden communities, PPR, structural holes
│   ├── verifier.py       # Mechanical verbatim-quote verifier against DuckDB full text
│   └── sync.py           # Zero-token deterministic Markdown frontmatter/wikilink → DuckDB sync
├── mcp_server.py         # Single lean MCP server (≤ 6 tools, parameterized by `collection`)
└── packs/                # Swappable domain schemas, prompts & gates (core stays domain-agnostic)
    ├── study_partner/    # Immutable ZH/VI/EN corpus + bi-temporal personal graph + Non-Teaching Gate
    ├── litgraph_papers/  # Research paper ontology + cross-family adversarial kill-gate
    └── eng_books/        # 320 engineering books + code-snippet retrieval
```

### Embedding & Reranker Configuration (Per Collection)

- **Default Embedder:** **`EmbeddingGemma 2`** (Apache 2.0, 740M total / 270M text-only, 8,192-token context, 768d with Matryoshka truncation to 512d/256d, 78.68 MTEB Code, native text/image/audio/video shared space). **Critical:** run in **`bfloat16` or `float32`** only (`float16` produces NaNs or degraded vectors).
- **Optional Multilingual Fallback:** **`jina-embeddings-v5-text-small`** (677M, 32K context, 1024d, 67.0 MMTEB, `CC BY-NC 4.0` — personal/non-commercial collections only). Store `embedding_model` and `embedding_dim` in per-collection metadata so collections can mix models cleanly.
- **Stage-2 Rerankers (Keep, Never Replace):** Keep **`BGE multilingual`** for VI/ZH/EN collections (closing the raw multilingual text gap between EmbeddingGemma 2 and Jina v5) and **`Ettin`** for English/code collections.

---

## 3. Three-Layer Memory & Two-Layer DuckDB + SKOS Schema

Memory is strictly partitioned into three isolated layers:

| Layer | Storage | Contents | Write Path & Mutability |
| :--- | :--- | :--- | :--- |
| **1. Primary Corpus** | `raw/` + Qdrant + DuckDB Corpus Tables | *Zhuan Falun* + crawled supporting texts (aligned **ZH / VI / EN**), SKOS concepts anchored in Chinese, cross-lecture edges, Leiden communities | Ingestion pipeline only (**Immutable**) |
| **2. Personal Study Wiki & Graph** | `wiki/` (Git Markdown) + DuckDB Personal Tables | Dated debrief reflections, bi-temporal understanding states, open questions, `open_clarifications` queue | Post-debrief + Dream job (**Append-first / versioned**) |
| **3. Thin Partner Memory** | `harness/partner-memory.md` + `harness/prompts/` | Debrief language habits (VI default, EN secondary, ZH anchor), validated 1-line empirical micro-skills (≥ 3 confirmations), rare post-trajectory `SKILL.md` skills | Dream job via approved Yes/No diffs (**Consolidated & pruned**, < 150 lines) |

### DuckDB Schema (Two-Layer Graph + SKOS Primitives)

1. **Corpus Layer (Immutable after Ingest):**
   - `corpus_passages(passage_id, collection, work_id, chapter_id, lang, text, aligned_group_id)` — stores verbatim ZH, VI, and EN passages sharing an `aligned_group_id`.
   - `corpus_concepts(concept_id, collection, pref_label_zh, pref_label_vi, pref_label_en, alt_labels, community_id, has_primary_source, status)` — SKOS-style multilingual concept model separating language-independent IDs from localized labels.
   - `corpus_edges(src_concept_id, dst_concept_id, rel_type, evidence_passage_id, status)` — uses loose SKOS edges (`broader`, `narrower`, `related`, `context_variant`) rather than rigid OWL `is-a` subsumption. `status` is `AI_INFERRED` or `CERTIFIED`.
   - **No-Silent-Merge Rule:** Reject automatic merging of duplicate names/slugs across VI/EN/ZH without explicit aliasing (prevents conflating distinct philosophical concepts that share a translated word).
2. **Personal Understanding & Clarification Layer (Bi-Temporal):**
   - `reflections(reflection_id, session_file, created_at, summary_vi, raw_excerpt, kind)` — `kind` ∈ `{insight, question, term_note}`.
   - `understanding_states(state_id, concept_id, reflection_id, valid_from, superseded_at, note, status)` — tracks chronological deepening without overwriting earlier states.
   - `reflection_links(reflection_id, target_type, target_id)` — pointers to immutable `passage_id` or `concept_id`.
   - `open_clarifications(clarification_id, concept_id, question_vi, quote_refs, status, created_at, resolved_at)` — shared canonical store for Dual-Channel Proactive Clarification (`status` ∈ `{open, addressed_in_chat, resolved, retracted}`), also indexed in Qdrant for runtime semantic lookup.

### Git-Backed LLM Wiki Layout

```text
study-partner/
├── raw/                          # Immutable crawled texts (ZH / VI / EN)
├── sessions/
│   └── 2026-12-21-0930.md        # Raw saved debrief transcripts
├── wiki/
│   ├── INDEX.md                  # Compact top-level map rebuilt by Dream job
│   └── concepts/
│       └── <canonical-slug>.md   # Canonical ZH/VI/EN anchor + chronological Evolution Log
├── harness/
│   ├── partner-memory.md         # Thin interaction rules + 1-line micro-skills (loaded via MOIM)
│   ├── dream.yaml                # Goose recipe for idle consolidation
│   ├── prompts/                  # Versioned system & gate prompts (schema-style)
│   └── skills/                   # Capped at 2–3 compact post-trajectory SKILL.md folders
└── data/
    └── knowgraph.duckdb          # Two-layer corpus + personal graph
```

---

## 4. Lean MCP Tool Surface (≤ 6 Tools During Live Debrief)

All tools accept `collection` (defaulting to `study_partner` in this pack) and expose concise semantic parameter names:

| Tool | Purpose |
| :--- | :--- |
| `search` | Hybrid Qdrant vector + BM25 + stage-2 reranker search across `collection`, returning a `check_answerable` grounding flag and aligned ZH/VI/EN metadata. |
| `read_chunk` | Fetch exact verbatim passage + aligned Chinese/Vietnamese/English siblings by `passage_id` or `aligned_group_id`. |
| `get_chapter` | Retrieve surrounding verbatim chapter context when checking nuance. |
| `subgraph_around` | Return immutable corpus neighbors AND your dated `understanding_states` for a concept. |
| `evidence_for` | Return exact verbatim `passage_id` citations backing any corpus edge. |
| `find_gaps` | Compute structural holes between your Personal Graph and the Corpus Graph (e.g., closely linked passages you have not debriefed on yet). |

---

## 5. FastAPI ACP Proxy: Fail-Closed Boundary Gate & Dual Clarification

Because Goose `Stop` hooks are **always fail-open**, all hard guardrails and runtime clarification injections execute inside your **Python FastAPI ACP proxy** between `goose serve` and the local web UI:

### A. Pre-Turn: Dual-Channel Proactive Clarification

1. **Method 1 — Runtime Hybrid-Search Injection (In-Flow):** Before forwarding your message to `goose serve`, FastAPI queries `open_clarifications` (`status = 'open'`) via hybrid search. If a pending question matches your current topic above threshold, FastAPI appends a compact `[Pending Clarification Context]` block **after** the static prefix (preserving oMLX KV cache) so the agent can naturally weave it in (*"On that topic, there's a part I'm not completely clear on..."*) without interrupting abruptly.
2. **Method 2 — Collapsed "Questions Inbox" Folder (Async Pull):** Unresolved `open_clarifications` are simultaneously rendered as pre-seeded chat threads inside a **collapsed sidebar folder** (`Open Questions (N)`) with a quiet badge.
3. **Collision Handling:** Both channels share the same `clarification_id`. If you answer via Method 1, the idle Dream job marks it `resolved` and retracts the stale inbox thread. If you also answer the inbox thread before Dream runs, Dream synthesizes *both* responses as richer evidence into `wiki/`.

### B. Post-Turn: Fail-Closed Boundary & Grounding Gate

FastAPI buffers `agent_message_chunk` output before streaming final confirmation to the browser:

1. **Gate A — Mechanical Verbatim-Quote Verifier (Deterministic Python):** Extracts quoted passages and citations, verifying exact substring match against DuckDB `corpus_passages`. On mismatch → injects hidden ACP retry prompt (`"Quote mismatch on [X]; re-fetch verbatim via read_chunk"`).
2. **Gate B — Non-Teaching Boundary Check (Local Decision Model via oMLX `/v1/systemone`):** Calls **`LiquidAI/d1-omni-600M-MLX-fp16`** (1.2 GB; avoid 4-bit) or **`LiquidAI/d1-3B-MLX-8bit`** (3.72 GB) in a single zero-output-token forward pass (calibrated on 30–50 logged Stage 1/2 turns; fallback: short NemoChonk rubric). Flags (a) authoritative doctrinal lecturing, (b) telling you what you *should* understand, or (c) breaking conversational restraint. On failure → triggers bounded retry.
3. **Retry Cap & Fail-Closed Fallback:** Maximum **2 automatic retries** per turn; if still failing, fails closed by displaying only the verified verbatim ZH/VI/EN passages retrieved during the turn.

### C. Local Web UI Surface

- **Primary view:** Clean, calm single-stream chat interface with expandable side-by-side **ZH / VI / EN** verbatim quote cards and a top banner for 5-second **Approve / Reject** Dream diff cards.
- **Collapsed sidebar folder:** `Open Questions (N)` for Method 2 async clarifications.
- **Optional nice-to-have drawer (v1.0):** Collapsible read-only side panel to visually browse `wiki/concepts/<slug>.md` and DuckDB graph links without cluttering chat.

---

## 6. Idle-Time "Dream" Job & Two-Speed Self-Improvement

- **Trigger:** macOS `launchd` when Mac M3 is idle and plugged in (nightly or after ≥ 3 new `sessions/*.md` files).
- **Execution:** `goose run --recipe harness/dream.yaml --no-session --output-format json` on a fresh Git branch (`dream/YYYY-MM-DD`) — never mutating `main` in place.
- **4-Phase Cycle:**
  1. **Orientation:** Read `wiki/INDEX.md`, `harness/partner-memory.md`, `open_clarifications`, and new `sessions/*.md` since last merged Dream commit.
  2. **Wiki, Graph & Inbox Consolidation:** Append dated entries to `wiki/concepts/<slug>.md` (converting relative dates to absolute `YYYY-MM-DD`), run deterministic Markdown→DuckDB sync, update bi-temporal `understanding_states`, refresh `find_gaps` leads, retract resolved `open_clarifications` (or synthesize multi-answer exchanges), and rebuild `wiki/INDEX.md`.
  3. **Weakness Mining & Bounded Proposals:** Mine transcripts and Boundary Gate retry logs for friction:
     - **1-Line Empirical Micro-Skills:** Propose concise retrieval/terminology rules (e.g., VI↔ZH mappings) only after ≥ 3 session confirmations; auto-retire on contradiction.
     - **Post-Trajectory `SKILL.md` Drafts (Rare):** Draft reusable procedural skills *only* from verified past trajectories—never speculatively pre-task—and cap active skills at 2–3 per task.
     - **Queue New Clarifications:** Add high-value unresolved ambiguities (with raw ZH/VI/EN quote references) to `open_clarifications`.
  4. **Verification & Two-Speed Merge Gate:**
     - Run offline `pytest` + mechanical verbatim-quote verifier across all modified `wiki/` files.
     - **Auto-Merge:** Commits touching *only* `wiki/`, DuckDB graph data, and `open_clarifications` retractions merge automatically to `main` if all verifiers pass.
     - **Human-in-the-Loop Diff Card:** Any edit to `harness/partner-memory.md`, `harness/prompts/`, or `harness/skills/` stays on `dream/YYYY-MM-DD` for your 5-second **Approve / Reject** in chat.

---

## 7. Open Local Details to Fill at Stage 0

- **Hardware & Model Split:** `[Mac M3 Unified RAM]` and role assignment between **Qwen4** and **NemoChonk** on oMLX (live debrief vs. Dream consolidation).
- **Crawled Supporting Texts:** Local folder structure and file format (HTML / Markdown / JSON) and whether ZH / VI / EN files are already paragraph-aligned.
