# Which reranker should the study partner use?

Owner • Project maintainer · Last reviewed 2026-12-21 · [Baseline](baseline.md) · [Corpus](corpus.md) · [Stack](stack.md) · [Plan](plan.md)

**Keep the current route as a control. Test Qwen3-Reranker-0.6B first.** The Vietnamese examples show a ranking problem worth investigating. Every target was available in the first 40 candidates. Reranking moved one target into the top three and two out. A separate problem affects cross-language retrieval, where five of six exact target IDs never entered the pool.

## Local diagnostic on 2026-12-21

The following counts measure an exact target chunk ID in the primary results. A result can contain a useful translation elsewhere and still miss this check. No Chinese span, edition or quotation was graded. The [Stage 0 scorecard](baseline.md) remains untested.

| Retained group | Cases | Target present in 40 | Top 3 after fusion | Top 3 with current route | Top 3 with BGE alone |
| --- | ---: | ---: | ---: | ---: | ---: |
| Vietnamese | 7 | 7 | 5 | 4 | 4 |
| English | 2 | 1 | 0 | 1 | 1 |
| Chinese | 7 | 6 | 5 | 5 | 5 |
| Cross-language | 6 | 1 | 0 | 1 | 0 |
| **All** | **22** | **15** | **10** | **11** | **10** |

The current route gained three hits and lost two against fusion. English and Vietnamese combined stayed at 5/9. At ten results, the same three configurations scored 12, 14 and 14 of 22. Vietnamese alone improved from 6/7 to 7/7 at ten, illustrating why the reader’s first three results matter. Two English examples cannot decide which model handles English best.

### How to repeat this check

1. Use the sibling `../knowledge-base` checkout at `d861195` with its local configuration. Read `data/philosophy/eval.jsonl` (SHA-256 prefix `28c0931c205451`). Run its virtual environment offline, CPU only, four Torch threads and one interop thread. Use local cached weights, no remote code, and the loopback Qdrant `philosophy` collection of 6,904 points.
2. For each row call `knowledge_base/philosophy/search.py` → `hybrid_search(top_k=40, rerank=False, parallel=False)` with the original work and optional language filters. All 22 select Zhuan Falun. The six cross-language rows omit the language filter. The first attempt stopped on this missing key. The complete rerun used optional lookups and captured 40 candidates per row.
3. Use the cached Jina v5 small retrieval embedding (`6856e76bb7`), multilingual sparse tokens and BM25 with DBSF fusion. Score copies of those same lists via `_rank` using section title and child text. Plain ASCII selects [Ettin-150m-v1](https://huggingface.co/cross-encoder/ettin-reranker-150m-v1) (`025501c4e0`, eight queries). Other queries use [BGE v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3) (`953dc6f6f8`, length cap 512). Repeat the ASCII branch with BGE for the single-model control.
4. Score absent targets as misses without running their rankers. The completed diagnostic took 112 seconds including loading. Skipped calls and reused scores make this unsuitable for estimating production latency.

## What earlier measurements established

In the knowledge base, commit `52dd645` added Ettin for technical books on 2026-05-28. On 2026-09-28, `ae2fd6c` introduced BGE for philosophy, `3cbd891` added language routing and `5164036` limited parallel results to two nearest chunks per translation.

- **September.** `data/philosophy/ablation.json` reports routed top-ten recall of 13/15 EN, 13/15 VI, 12/15 ZH and 15/15 cross-language. The same 60 examples selected the configuration at depth 80. `C4-report.md` §C4d and `eval-final.txt` report 13/15 cross-language after narrowing parallels.
- **October.** `data/bench/gate-philosophy-b.md` reports filtered hits rising from 50 to 51 of 60 after expansion, while unfiltered hits fell from 43 to 34. Comparing `gate-philosophy-b/run-20260930T235222Z/b-{live,candidate}.json` shows ten losses and one gain. New works occupied at least nine of ten returned slots in six losses. Those traces lack the full candidate lists needed to isolate the reranker.
- **December.** `d861195` removed 38 labels for dropped works. `scripts/eval_philosophy.py` still requires 60 rows on its default path, scores ten results and accepts cross-language matches through parallels. Use the 22 retained rows for diagnostics only.

## Proposed comparison and replacement rule

Freeze the [six comparison variants](rank-variants.csv) before tuning. For each query and search scope, save the same 40 fused candidates used by a normal `top_k=5` request. Score the first three after each rerank. Separately replay real `top_k=3` requests, which retrieve only 30 candidates. Keep model, corpus, filters and alignment fixed while comparing ranking.

- **A–D** cover fusion alone, current ASCII routing, BGE alone and explicit routing. D applies one model to the whole pool. Use Ettin only for a verified English query with all English candidates. Otherwise use BGE throughout. Never mix raw scores from the two models. Probe Vietnamese with and without accents, English with Chinese terms and English requests for Chinese originals.
- **E** tests the instruction-aware [Qwen3-Reranker-0.6B](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B) under Apache 2.0 with one fixed instruction to prefer passages directly supporting the requested wording. Reserve [4B](https://huggingface.co/Qwen/Qwen3-Reranker-4B) for persistent ordering errors with measured resource headroom.
- **F** compares [Jina reranker v3.5 MLX](https://huggingface.co/jinaai/jina-reranker-v3.5-mlx) only on eligible private noncommercial runs under CC BY-NC 4.0. It scores multilingual lists together. Repeat with original, reversed and seeded shuffled order to expose position effects. Neither challenger was benchmarked here.

Classify misses in order. A missing candidate calls for coverage, filter or retrieval work. A surviving target below third calls for ranking work. A top-three passage with the wrong Chinese span calls for alignment repair. Record warm median and p95 rerank and verified-display time, peak unified memory and model time to first token with the chat model resident. Replace the current route only if an independent repeat improves verified top-three hits, reaches at least 13/15 with no language regression, preserves the under-five-second warm model target and fits the agreed memory and display budgets. Hold on ties or missing measurements. Recheck after changing the corpus, model or routing.
