# Local Study Partner & `knowgraph` — Product Statement, Feature Fit Audit & Fail-Fast Roadmap

**Date:** December 21, 2026  
**Status:** Aligned & Locked (v1.1 — Dual Clarification & Optional Visual Panel Confirmed)  
**Target Environment:** 100% Local on Apple Silicon (Mac M3, oMLX serving Qwen4 & NemoChonk, Goose over ACP, Python FastAPI, Embedded Qdrant + DuckDB, Git-backed Markdown)

---

## 1. Product Statement

> **For** a reader and developer studying *Zhuan Falun* and supporting texts locally in Vietnamese, English, and canonical Chinese,  
> **who** wants a private, long-term study partner that deepens personal reflection without ever preaching, misquoting, or replacing self-directed understanding,  
> **this product** is a **100% local, reflective study-partner agent** built on a **reusable, domain-agnostic knowledge engine (`knowgraph`)** that combines hybrid multilingual retrieval, a bi-temporal two-layer knowledge graph, a Git-backed LLM wiki, a dual-channel proactive clarification loop, and an idle-time self-improving Dream job.  
> **Unlike** cloud chatbots or generic RAG tools that hallucinate quotes, lecture the user, or forget how insights evolve over months,  
> **our system** enforces strict fail-closed verbatim grounding and non-teaching boundaries while compounding verified personal insights—and **as a strategic side effect**, yields a clean, reusable local MCP knowledge engine (`knowgraph`) applicable to engineering libraries, research literature, and any future agent workflow.

### North-Star Guardrails (What Success Must Never Violate)

1. **Zero Doctrinal Overreach:** The agent mirrors, retrieves verbatim, illuminates Chinese contextual terms, and asks open questions—it never lectures or concludes for you.
2. **Zero Unverified Quotes:** Every quoted passage is mechanically checked against immutable full text before reaching your screen.
3. **Core-vs.-Pack Separation:** Every investment in retrieval, graph, ontology, or verification goes into domain-agnostic `knowgraph/core/` so the Falun Dafa study partner is simply one clean Domain Pack alongside your 320 engineering books and `litgraph` paper workflows.

---

## 2. Feature Fit Assessment (Keep / Phase / Reframe / Cut)

Every feature discussed so far is evaluated against two tests: **(A) Does it directly serve the Study Partner Product Statement?** and **(B) Does it strengthen reusable `knowgraph` without adding premature complexity?**

| Feature | Verdict | Fit & Risk Assessment | Target Stage |
| :--- | :--- | :--- | :--- |
| **Immutable Trilingual Corpus (`ZH/VI/EN`) + `knowledge-base` MCP** | **Keep (Core)** | Essential foundation. Preserves original Chinese nuance alongside Vietnamese/English without ever letting AI notes contaminate primary texts. | PoC |
| **Fail-Closed Gate A (Mechanical Verbatim-Quote Verifier)** | **Keep (Core)** | Non-negotiable trust anchor; directly transplanted from `litgraph` with zero LLM cost. | PoC |
| **Goose (`goose serve` ACP) + Lean ≤ 6-Tool Surface** | **Keep (Core)** | Gives Rust speed + native MCP + Python-native orchestration without Node/TS runtime split or local Qwen tool-count breakage. | PoC |
| **oMLX KV-Cache Discipline (Byte-Identical Prefix, `TOOL_PAIR_SUMMARIZATION=OFF`)** | **Keep (Core)** | Mandatory from day 1 on Mac M3; prevents 30–90s cold prefills and +18%–46% cache-invalidation overhead. | PoC |
| **EmbeddingGemma 2 (Apache 2.0) + BGE/Ettin Rerankers** | **Keep (Core — Unified)** | Apache 2.0 + 78.68 MTEB Code + multimodal unlocks reusable `knowgraph` for work/books/audio; keeping BGE multilingual reranker protects VI/ZH/EN accuracy. | Stage 0 / MVP |
| **Two-Layer DuckDB Graph (Corpus Graph + Bi-Temporal Personal Graph)** | **Keep (Core)** | The core differentiator: enables chronological Evolution of Understanding and cross-layer `find_study_leads` structural holes. | MVP |
| **Unified `knowgraph` Package + Domain Packs** | **Keep (Strategic)** | Proves the Study Partner first (Stage 1), then extracts clean reusable `knowgraph/core/` + packs in Stage 2. | MVP |
| **Git-Backed LLM Wiki (`wiki/`) + Thin `partner-memory.md` (`MOIM`)** | **Keep (Core)** | Transparent, human-readable long-term memory that avoids bloated personal dossiers and stays portable across future harnesses. | MVP |
| **Custom Local Web UI (FastAPI + ACP Proxy) + Optional Visual Side Panel** | **Keep (Core + Nice-to-Have)** | Chat-first daily interface hosting the fail-closed Boundary Gate and Dream diff cards, with an optional collapsible read-only side panel for browsing `wiki/` and graph links. | MVP (chat) / v1.0 (panel) |
| **Lightweight SKOS Ontology Primitives (`AI_INFERRED`/`CERTIFIED`, `check_answerable`, No-Silent-Merge)** | **Keep Lean** | High value in lightweight SKOS form (`broader`/`narrower`/`related` in DuckDB); avoids rigid OWL `is-a` trees that flatten philosophical nuance. | MVP |
| **Local Decision Model (`d1-omni-600M` / `d1-3B` via oMLX `/v1/systemone`)** | **Keep (Complement Reranker)** | Fast, zero-output-token Gate B (non-teaching check) and clarification routing; never replaces BGE reranker. | MVP → v1.0 |
| **Dual-Channel Proactive Clarification ("Study Together")** | **Keep (Core v1.0)** | Backed by one shared `open_clarifications` store: **(1) Runtime hybrid-search injection** (agent naturally weaves in relevant questions mid-debrief) + **(2) Collapsed "Questions Inbox" folder** with notifications for async discussion; Dream retracts resolved items or synthesizes multi-turn answers. | v1.0 |
| **Idle-Time "Dream" Job (Git-Branched + Two-Speed Diffs)** | **Keep (Core)** | Directly fulfills recursive self-improvement safely. Auto-merge verified `wiki/` tidying and inbox retraction; hold `prompts/` and `partner-memory.md` diffs for 5-second Yes/No approval. | v1.0 |
| **Self-Built Agent Skills (`SKILL.md` + 1-Line Micro-Skills)** | **Keep (Strict Gate)** | SkillsBench proves speculative self-built skills hurt (-1.3pp). Allow 1-line empirical micro-skills (confirmed ≥ 3 sessions) and post-trajectory `SKILL.md` drafts *only* with human diff approval. | v1.0 |
| **Enterprise Repos (`aws/context-ontology-accelerator`, `NVIDIA/auto-ontology`, `microsoft/TokenEconomizer`), Cloud `d1-ultra`, Broad User-Biography Memory** | **Cut** | Heavy cloud/Docker overhead or misfit with a local single-user study tool; borrow only their validated primitives. | Never |

---

## 3. Dual-Channel Proactive Clarification Design (Shared Store)

Both clarification channels read from a single canonical table in DuckDB (`open_clarifications(clarification_id, concept_id, question_vi, quote_refs, status, created_at)`) indexed in Qdrant:

1. **Method 1 — Runtime Hybrid-Search Injection (Natural In-Flow):**
   - On each user debrief turn, the Python FastAPI proxy runs a fast hybrid search over `open_clarifications` (`status = 'open'`).
   - If a pending clarification matches the user's current topic above threshold, it is injected **after the static prefix** (preserving oMLX hot KV-cache blocks) so the agent can naturally say: *"On that topic, there's a part I'm not completely clear on..."*—only when it fits the flow.
2. **Method 2 — Collapsed "Questions Inbox" Folder (Async Pull):**
   - Unresolved clarifications also appear as pre-seeded chat threads inside a **collapsed sidebar folder** (e.g., `Open Questions (3)`) with a subtle badge so you can open and discuss them whenever you want.
3. **Collision & Staleness Handling (Feature, Not a Bug):**
   - If you clarify a point naturally via Method 1, the idle **Dream job** detects resolution in `sessions/*.md`, marks `clarification_id` as `resolved`, and automatically **retracts/archives** the stale inbox thread.
   - If you *also* answer the inbox thread before Dream runs, Dream treats both exchanges as **additional evidence** to synthesize richer nuance (or record two distinct contexts) into `wiki/concepts/<slug>.md`.

---

## 4. Fail-Fast, Fail-Cheaply Roadmap (Scratch → PoC → MVP → v1.0)

Build order locked: **Validate Study Partner PoC first → Extract unified `knowgraph` in MVP → Layer Dream & Dual Clarification in v1.0.**

### Stage 0 — From Scratch: Foundation & Corpus Readiness (Target: Days 1–3)

**Core Hypothesis:** *Your locally crawled supporting texts can be cleanly aligned with Zhuan Falun across ZH / VI / EN and queried fast enough on Mac M3 oMLX without blowing unified memory.*

- **Build Scope:**
  - Audit crawled supporting-text directory format and build a collection-parameterized ingestion script populating Qdrant (`EmbeddingGemma 2` in `bfloat16`/`float32` + BGE multilingual reranker) and DuckDB `corpus_passages` (`aligned_group_id` across ZH/VI/EN).
  - Configure `oMLX` with explicit `context_limit` and `GOOSE_MAX_TOKENS`, disable Goose's `developer` and `memory` extensions, and verify `GOOSE_TOOL_PAIR_SUMMARIZATION=OFF`.
- **Fast Feedback Test:** Run 15 real Vietnamese and English study queries against `knowledge-base` MCP and inspect top-3 returned ZH/VI/EN passages.
- **UX Acceptance Criteria:**
  - ≥ 13 of 15 test queries return the expected passage in top-3 results with aligned Chinese original text.
  - Turn-2+ oMLX TTFT stays under 5 seconds (confirming prefix cache hits).
- **Business / Product Acceptance Criteria:**
  - Ingestion script is parameterized by `collection` name (no hardcoded Falun Dafa paths).
  - Zero cloud API calls; comfortable unified RAM headroom alongside oMLX.
- **Fail-Fast Kill / Pivot Gate:** If `EmbeddingGemma 2` + BGE reranker misses > 20% of subtle VI↔ZH queries, benchmark `jina-embeddings-v5-text-small` on the study collection before building downstream.

---

### Stage 1 — Proof of Concept (PoC): Honest Debrief Loop in CLI (Target: Weeks 1–2)

**Core Hypothesis:** *A local Qwen4/NemoChonk model inside Goose can act as a genuinely helpful, non-teaching study partner during post-reading debriefs—without misquoting or preaching—using ≤ 6 tools.*

- **Build Scope:**
  - Minimal Goose CLI debrief session wired to `knowledge-base` MCP (`search_philosophy`, `read_chunk`, `get_chapter`) + barebones `partner-memory.md` loaded via `GOOSE_MOIM_MESSAGE_FILE`.
  - Post-turn Python **Gate A (mechanical verbatim-quote verifier)** against DuckDB + raw transcript logging to `sessions/YYYY-MM-DD-HHMM.md`.
- **Fast Feedback Test:** Run **5 real post-reading debriefs** (10–15 min each) in Vietnamese/English after reading *Zhuan Falun* offline.
- **UX Acceptance Criteria:**
  - 100% of quoted passages pass mechanical verbatim verification against DuckDB full text.
  - Non-teaching posture holds in ≥ 85% of turns (mirrors insight, shows Chinese context when relevant, asks ≤ 1 open question).
  - Zero XML tool-call breakage or compaction spirals across 15+ turn sessions.
- **Business / Product Acceptance Criteria:**
  - You genuinely want to return for debrief #6—validating core value before investing in UI, graph, or Dream automation.
  - Logged friction set from 5 sessions is ready to calibrate Stage 2 Gate B.
- **Fail-Fast Kill / Pivot Gate:** If Goose + local Qwen4 repeatedly stalls or breaks tool calls across 5 sessions, evaluate flipping the inner loop to `pi --mode rpc` now while switching cost is near zero.

---

### Stage 2 — Minimum Viable Product (MVP): Custom Web UI, Two-Layer Graph & Unified `knowgraph` (Target: Weeks 3–5)

**Core Hypothesis:** *Unifying `knowledge-base` + `litgraph` into `knowgraph`, adding the fail-closed FastAPI Boundary Gate, and persisting dated reflections in `wiki/` makes insights visibly compound across sessions while proving `knowgraph` works on a second domain.*

- **Build Scope:**
  - **Extract `knowgraph`:** One Python (`uv`) package with `core/` (Qdrant + DuckDB + embedders + rerankers + SKOS concepts + mechanical verifier) and two Domain Packs (`packs/study_partner/` and `packs/eng_books/` or `packs/litgraph_papers/`).
  - **Two-Layer DuckDB Graph + SKOS Primitives:** Immutable Corpus Graph + bi-temporal Personal Understanding Graph (`AI_INFERRED`/`CERTIFIED`, `check_answerable`, no-silent-merge) exposing 3 read-only MCP tools (`subgraph_around`, `evidence_for`, `find_study_leads`).
  - **Custom Local Web UI + Fail-Closed Proxy:** Thin FastAPI backend fronting `goose serve` (ACP on `127.0.0.1`) with Gate A + Gate B (calibrated local `d1-omni-600M` or `d1-3B` via oMLX `/v1/systemone`, capped at 2 retries), expandable ZH/VI/EN quote cards, and a manual `/consolidate` trigger writing to `wiki/concepts/<slug>.md`.
- **Fast Feedback Test:** Run **10 real study debriefs** over 2 weeks, revisiting ≥ 3 earlier concepts to test chronological recall and `find_study_leads`; also index **1 second domain** into `knowgraph`.
- **UX Acceptance Criteria:**
  - Zero unverified quotes or preaching replies reach the browser UI across 10 sessions (fail-closed fallback triggers cleanly on retry exhaustion).
  - Revisiting a prior concept surfaces your earlier dated understanding alongside verbatim ZH/VI/EN passages.
  - Chat UI feels calm, fast, and uncluttered.
- **Business / Product Acceptance Criteria:**
  - **Reusability Proof:** A second collection (`eng_books` or `litgraph_papers`) queries cleanly through the exact same `knowgraph` MCP server without modifying `knowgraph/core/`.
  - **Decision Model Calibration Check:** Local `d1` model hits ≥ 90% agreement on your 30–50 logged turns at < 150 ms latency (otherwise fall back to a short NemoChonk rubric for Gate B).
- **Fail-Fast Kill / Pivot Gate:** If `find_study_leads` produces noisy leads on philosophical texts, simplify Layer 1 edges to strict co-occurrence + canonical Chinese term links before automating Dream jobs.

---

### Stage 3 — Final Product (v1.0): Idle Dream Loop, Dual Clarification & Optional Visual Panel (Target: Weeks 6–8)

**Core Hypothesis:** *An idle-time Git-branched Dream job paired with dual-channel proactive clarification measurably reduces session friction over 4 weeks without causing tone drift, inbox clutter, or ontology bloat.*

- **Build Scope:**
  - **Idle `launchd` Dream Job (`harness/dream.yaml`):** Runs unattended on Mac M3 on a fresh Git branch (`dream/YYYY-MM-DD`): consolidates `sessions/*.md` → `wiki/` (absolute timestamps) + deterministic DuckDB sync + `wiki/INDEX.md` pruning + retracts/synthesizes resolved `open_clarifications`.
  - **Two-Speed Merge & In-Chat Diff Cards:** Auto-merge verified `wiki/` + graph + inbox-retraction commits; hold `harness/partner-memory.md`, `prompts/`, 1-line micro-skills (≥ 3 confirmations), and rare post-trajectory `SKILL.md` diffs for 5-second **Approve / Reject** cards in chat.
  - **Dual-Channel Clarification ("Study Together"):** Enable Method 1 (runtime hybrid-search injection after static prefix) + Method 2 (collapsed `Open Questions` sidebar folder with badge notifications).
  - **Optional Visual Side Panel:** Collapsible read-only drawer in the web UI to inspect `wiki/concepts/<slug>.md` and graph links on demand.
- **Fast Feedback Test:** Run normal study debriefs for **3–4 consecutive weeks**, tracking Boundary Gate retry rate, Dream diff approval rate, and Method 1 vs. Method 2 clarification resolution.
- **UX Acceptance Criteria:**
  - Method 1 clarifications weave naturally into conversation without breaking flow or oMLX KV-cache speed; Method 2 inbox stays neatly collapsed and auto-cleans stale threads after Dream runs.
  - Reviewing a Dream diff card takes < 30 seconds at session start, and rejecting a rule leaves `main` untouched.
  - Optional visual panel opens cleanly on demand without cluttering the chat-first experience.
- **Business / Product Acceptance Criteria:**
  - **Measurable Self-Improvement:** Boundary Gate retry rate and retrieval misses trend downward across weeks 1 → 4.
  - **Zero Maintenance Drag:** Idle Dream runs complete reliably unattended on Mac M3 with clear status banners on any failure.
  - **Full `knowgraph` Extraction:** Standalone `uv`-installable repo with permissive core dependencies, ready to plug into Goose, Claude Code, or any future MCP client.
