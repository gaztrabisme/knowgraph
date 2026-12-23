# Private study partner implementation

Owner • Project maintainer · Last reviewed 2026-12-21 · [Startup](../README.md) · [Decisions](decisions.md) · [Acceptance](plan.md)

## Read one passage

Use the browser’s **Search scope** menu or `./study cli --work zhuan-falun` to focus a debrief on one book. In the [interactive replay](benchmark.md#interactive-replay), this scope recovered 9 of 22 specific main-text targets in the top three, including 5 of 7 Vietnamese targets. Searching all works recovered 3 of 22 and 0 of 7 respectively. These labels give no credit to relevant alternatives in other books.

The default `auto` recognizes “Chuyển Pháp Luân”, “Zhuan Falun” and “转法轮” in the current query, including an explicitly answered inbox question. Choose `all` to override this detection. The browser sends each selection with the individual turn. The CLI flag applies for that run. The reader sees the effective search scope even on abstention. A forced single-book search never expands on a miss. Each comparison card stays within the primary result’s work and section.

Ask in Vietnamese or English. The CLI and single-user browser both require literal support in a candidate passage. For a query containing Chinese, every Chinese phrase must occur in the primary passage. Otherwise, more than two thirds of distinct content words must match. This conservative heuristic can miss paraphrases. Comparison cards must share a work and section. They are independent readings. Neither paragraph alignment nor equivalent meaning has been established.

**Gate A** re-reads the exact passage and checks collection, ID, script, work, edition, source hash, offsets and full text. Strict OpenCC comparison can reject valid source variants. No conversion occurs. Audit against the external source separately with `knowgraph.ingest --audit`.

**Gate B** permits the local model to select exact Simplified Chinese terms, each one to six characters, and a focus. Python renders a bounded question about context, wording or relationships. It never streams model prose. After at most two retries, the reader sees only verified passages or an abstention. A failed provider stops early. Use passages-only mode for direct evidence without conversation.

## Local boundaries

Goose ACP runs over stdio from the pinned binary in a fresh temporary profile. No built-ins or MCP servers are requested. A macOS sandbox limits access to user files, child execution and outbound connections. A one-use loopback relay accepts only the expected prompt and sends its own fixed schema and system message to oMLX. Goose receives a temporary relay token. The oMLX key remains in Python. Do not expose the local browser or relay through a proxy.

Of the last two exchanges, only turns with the same effective scope may inform the model. One relevant clarification can also appear. Only approved plain text in `personal/state/harness/partner-memory.md` is re-read for each model turn, at most 149 lines and 8 KiB. Prompt and skill proposals are reviewable data. They are never executed. Private notes remain distinct from source text. Consolidate manually and inspect changes before approval.

## Checks and limits

- Headless Chromium exercised fixture chat, highlighted terms, notebook and consolidation at 390 and 1152 pixels. Synthetic tests cover citation substitution, cross-section rejection, retries, same-origin checks and invalid approval types.
- A fresh stdio session exercised all six tools against a demo collection. Initial model loading contacted a Hugging Face metadata endpoint. After setting offline flags before import, a separate Python audit hook recorded zero attempted non-loopback destinations in the repeated demo and in a synthetic Goose turn. Native libraries and other processes are outside that observation.
- An isolated live ACP trial with three synthetic rain passages returned a checked question in 94.601 seconds under concurrent load. This measures one buffered operation. It cannot establish warm latency, conversational quality or retrieval acceptance.
- A later two-turn run on the real index used a throwaway journal. The first Vietnamese prompt returned three checked cards after model abstention in 37.498 seconds. English returned a checked question with three cards in 5.876 seconds. No retries or attempted external Python connections were observed. All six browser examples independently returned at least one checked card. Two returned all three languages.
- Notebook tests used the actual private SQLite journal, temporary Git branches and rebuilt DuckDB links. The journal keeps both responses to an open clarification and resolves it once at consolidation. The inbox matches Unicode terms and Han bigrams. It has no semantic index. Protected approvals are strict, single-use decisions. The browser and CLI call Dream to verify evidence before publishing history.
- Seeding the initial index produced 31,716 inferred study neighbors and one demo pair. A second run preserved the sorted edge hash. Each edge had both endpoint passage IDs. Only explicit owner approval certifies a link. New evidence resets certification. Missing linked passages block evidence output.

## Repeat timing privately

Use one CLI process. Start a new session, submit `Đọc lại 心性`, then repeat at least five times without restarting. Record whether the local model is already loaded, other work on the host, retrieval mode and attempts. Repeat with English. Keep inputs and full logs outside this project.

Read `$KNOWGRAPH_HOME/metrics/turns.jsonl` by session. Each entry records time, status, attempt count and seconds spent in retrieval, model calls and verification. Observe first visible reply separately. This counter excludes session persistence and browser rendering. Model TTFT requires a separate instrumented local streaming measurement. The buffered relay cannot supply TTFT. Keep that gate open.

| Status | Reader experience |
| --- | --- |
| `verified` | A checked question with exact source cards |
| `passages_only` or `no_chinese` | Checked cards without a model question |
| `no_evidence` | Abstention without source cards |
| `abstained`, `invalid_choice` or `provider_unavailable` | Checked cards only after abstention, invalid output or provider failure |
