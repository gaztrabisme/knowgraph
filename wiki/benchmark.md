# M1–M2 • EmbeddingGemma 2 and six ranking variants

Owner • Project maintainer · Measured 2026-12-21 · [Plan](plan.md) · [Study trial](baseline.md) · [Earlier diagnostic](ranking.md) · [Corpus audit](corpus.md)

**Keep reranking off by default.** Qwen and Jina each improved the main-work directional probes from 8 to 11 top-three hits out of 16. Across all works Qwen reached 10 and Jina reached 9. Jina's advantage on the retained questions depended on candidate order. The reader’s held-out questions, verified bilingual spans, edition review, memory and end-to-end latency still need separate tests.

## Indexed evidence

The [importer](../knowgraph/ingest.py) pinned the reviewed registry at `../knowledge-base/data/philosophy/works.json` by SHA-256. It selected included, non-derived English, Vietnamese and Simplified Chinese records. For each child it located the ordered text in the source Markdown while allowing extraction whitespace to differ. It stored the original slice, character offsets, relative source path, SHA-256 of the entire file, edition, work, section, language and child ID. The audit replayed every row. Headings and gaps outside those spans need independent coverage review. Keep [new acquisitions](acquisition.md) separate until validated.

| Registry language | Stored passages | Flagged for script review | Passed current Gate A |
| --- | ---: | ---: | ---: |
| Vietnamese | 16,077 | 7 | 16,070 |
| English | 8,332 | 7 | 8,325 |
| Simplified Chinese | 11,874 | 1,568 | 10,306 |
| Total across 106 works and 258 files | 36,283 | 1,582 | 34,701 |

All 36,283 slices matched their source files and hashes. The partner withholds a passage if OpenCC t2s changes any character. This conservative check can flag ambiguous wording or embedded Chinese in another language. Keep the original bytes intact and review flagged spans. One of 22 retained targets fails the script check. All 16 directional targets pass. Ranking counts below precede that check.

The full private index published 36,283 points after 71 batches. The readback matched every ID, language and work against DuckDB. The 105 supporting works contributed 14,305 Vietnamese, 9,866 Simplified Chinese and 7,508 English passages alongside 4,604 Zhuan Falun passages. The first 100 characters of one checked Falun Gong passage per language retrieved that passage first with and without the work filter in six hybrid searches. This is a coverage check using exact excerpts. Embedded Qdrant warns about performance beyond 20,000 points. No truncation was found. Measure sustained latency and contention before expanding further.

## Frozen main-work experiment

Both diagnostics cover the 4,604 indexed Zhuan Falun passages only. The first preserves all 22 target IDs, groups and language filters from `data/philosophy/eval.jsonl`, mapping zh to zh-Hans. Only the designated child ID counts. The second uses eight short topic cues in each direction from lecture openings 2–9. The [runner](../knowgraph/benchmark.py) verifies the target's lecture and literal cue in the target language before freezing. These synthetic probes test cross-language discovery. The two directions share topics and establish no paragraph-level alignment.

For each request the runner retrieves 40 candidates per channel under the same filters. SQLite FTS5 uses accent-sensitive word terms plus Han characters and bigrams. Qdrant scores normalized 768-dimensional vectors from `google/embeddinggemma-2` at revision `914f7f89142e33e77833254d9c9b90c3cef7303b`. Document and SearchQuery prompts use BF16 on MPS. Reciprocal rank fusion sums 1/(60 + rank) and breaks ties by passage ID. Freeze the first 40 unique IDs, titles and whitespace-normalized texts once. All [variants](rank-variants.csv) see the same pool. A top-three score takes the first three from this 40-item experiment.

| Variant | Retained @3 / 22 | @10 / 22 | VI @3 / 7 | Hans @3 / 7 | VI → Hans @3 / 8 | Hans → VI @3 / 8 | Directional @3 / 16 | @10 / 16 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A · Fusion | 9 | 12 | 5 | 4 | 3 | 5 | 8 | 11 |
| B · ASCII routing | 11 | 15 | 4 | 5 | 3 | 4 | 7 | 12 |
| C · BGE only | 11 | 16 | 4 | 5 | 3 | 4 | 7 | 12 |
| D · English query and entire pool | 11 | 16 | 4 | 5 | 3 | 4 | 7 | 12 |
| E · Qwen3 0.6B | 12 | 16 | 5 | 5 | 6 | 5 | 11 | 12 |
| F · Jina v3.5 MLX | 14 | 16 | 6 | 6 | 6 | 5 | 11 | 12 |

- **Candidate misses.** Only 16 of 22 retained targets and 14 of 16 directional targets appeared within 40. Both directional misses were Hans → VI. Count each as a miss for every variant. Skip the model call when the target is absent. The remaining misses concern rank. Neither measure establishes Chinese span correctness.
- **Routing.** B selects Ettin for ASCII queries. D requires an English label and an entirely English pool. Both otherwise use BGE. Run a single model per pool. BGE and Ettin used local CrossEncoder models on four CPU threads with a 512-token cap. E and F used standalone oMLX libraries with a shared retrieval instruction and an 8,192-token limit. Keep [Jina](https://huggingface.co/jinaai/jina-reranker-v3.5-mlx) restricted to eligible private noncommercial use. Model revisions and settings are in the runner.
- **Order sensitivity.** Jina produced 14, 12 and 13 retained top-three hits in original, reverse and shuffled order. Twelve hits persisted across all three. The corresponding directional counts were 11, 11 and 12 with ten persisting. Shuffle seed was 20261221 plus the zero-based case index. E and F each recovered one directional case the other missed in original order.
- **Timing.** Under concurrent indexing, median scored-call seconds on the retained cases were 15.70 for BGE (16 calls), 6.81 for Ettin (3), 10.83 for Qwen (16) and 3.20 for Jina (16). Devices, sequence caps and contention differed. Measure isolated cold and warm runs, including misses, memory and verified display time before choosing a runtime default.

## Interactive replay

The runner called `search` with reranking disabled and each original language filter intact. The top-three request at depth 30 and the first three results of a top-five request at depth 40 yielded identical aggregate counts within each scope. The main-work run used `hybrid_main_vectors_only`. The expanded run used `hybrid` across all 106 works. Neither used lexical fallback.

| Work filter | Retained @3 / 22 | VI / 7 | Hans / 7 | EN / 2 | Cross / 6 | Directional @3 / 16 | VI → Hans / 8 | Hans → VI / 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Zhuan Falun | 9 | 5 | 4 | 0 | 0 | 8 | 3 | 5 |
| All works | 3 | 0 | 3 | 0 | 0 | 6 | 1 | 5 |

Broadening the scope displaced six retained targets and two directional targets on net. Every target names a specific Zhuan Falun child, so useful material elsewhere receives no credit. Prefer the explicit work filter for known-work questions. Judge alternative works and equivalent passages independently before interpreting the decline as general relevance loss. Adding float32 normalization for direct image cache scoring preserved both frozen pool hashes on a fresh offline replay.

An offline image smoke test passed a synthetic 80×60 RGB image directly to the vision encoder. The 768-dimensional result had norm 0.99999994. Both returned passages belonged to `demo` with mode `image`. A Python audit hook observed no DNS or connection attempts. This exercises the image path without OCR. It does not measure image relevance or establish machine-wide network isolation.

## Frozen all-works follow-up

Keep the same 22 retained queries, direct target IDs, groups and language filters. Remove only the work filter and freeze 40 unique candidates per case from the full published corpus. The ten missing targets include six absent in both scopes and four lost after expansion. The resulting ceiling is 12 of 22, comprising five Vietnamese, six Simplified Chinese and one cross-language target.

| Variant | @3 / 22 | @10 / 22 | VI @3 / 7 | Hans @3 / 7 | EN @3 / 2 | Cross @3 / 6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A · Fusion | 3 | 9 | 0 | 3 | 0 | 0 |
| B · ASCII routing | 5 | 9 | 0 | 5 | 0 | 0 |
| C · BGE only | 5 | 9 | 0 | 5 | 0 | 0 |
| D · English query and entire pool | 5 | 9 | 0 | 5 | 0 | 0 |
| E · Qwen3 0.6B | 6 | 8 | 0 | 5 | 0 | 1 |
| F · Jina v3.5 MLX | 8 | 12 | 2 | 5 | 0 | 1 |

All six runs matched the same SHA-256 fingerprint `f2902340e82a7cd6c50a4c29b479294f137c8d7cb90398b1e2db68cf3c95755b` in `benchmark/expanded/pools.json`. Only original order was tested here. Jina recovered all available targets in its top ten. Its two top-three Vietnamese hits leave five misses, including two without the designated passage in the pool. Test both candidate coverage and order sensitivity on independently reviewed labels before any change to runtime defaults.

## Synthetic directional follow-up across all works

The same 16 cues, target IDs and groups were frozen separately in `benchmark/expanded/pairs/pools.json`, SHA-256 `2b33bdd8a81a1d87f77f7882433d2f46056677c12faab37f3e61fd1b952f23a5`. All variants used identical pools of 40 unique passages. The all-works scope lost three VI → Hans targets at the candidate stage. Five of eight VI → Hans and six of eight Hans → VI targets remained reachable.

| Variant | VI → Hans @3 / 8 | Hans → VI @3 / 8 | Combined @3 / 16 | Combined @10 / 16 |
| --- | ---: | ---: | ---: | ---: |
| A · Fusion | 1 | 5 | 6 | 10 |
| B · ASCII routing | 3 | 4 | 7 | 10 |
| C · BGE only | 3 | 4 | 7 | 10 |
| D · English query and entire pool | 3 | 4 | 7 | 10 |
| E · Qwen3 0.6B | 5 | 5 | 10 | 11 |
| F · Jina v3.5 MLX | 4 | 5 | 9 | 11 |

Qwen placed every reachable VI → Hans target in its top three. Jina missed one. Both recovered five of the six reachable Hans → VI targets. This difference is one synthetic case. Jina was tested in original order only here.

## Reproduction

The default private root is `~/Documents/Study/knowgraph-data`. Set `KNOWGRAPH_HOME` to relocate it or `KNOWGRAPH_INDEX_DIR` for a separate index. The DuckDB and lexical files live in `index/study_partner`. The importer resumes complete batches of 512 and publishes the full Qdrant directory after checking every ID. A process holding the local Qdrant lock can make another process fall back to lexical search. Inspect each result's `retrieval_mode` and `reranker`. A mode ending in `main_vectors_only` covers Zhuan Falun vectors alone. The [search API](../knowgraph/retrieval.py) supports `KNOWGRAPH_RERANKER` values `off`, `ascii`, `bge` and `language`. E and F remain offline experiments.

Run from the project root with locally cached weights. Avoid a second writer while ingestion runs. The independent `demo` collection contains two synthetic instrument descriptions.

```sh
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.ingest
"$py" -B -m knowgraph.ingest --audit
"$py" -B -m knowgraph.ingest --collection demo
"$py" -B -m knowgraph.benchmark report
"$py" -B -m knowgraph.benchmark report --pairs
"$py" -B -m knowgraph.benchmark report --expanded
"$py" -B -m knowgraph.benchmark report --expanded --pairs
"$py" -B -m knowgraph.benchmark replay
"$py" -B -m knowgraph.benchmark replay --pairs
"$py" -B -m knowgraph.benchmark replay --expanded
"$py" -B -m knowgraph.benchmark replay --expanded --pairs
```

To repeat on fresh pools, choose a new private directory. Append `--pairs` to every benchmark command for the directional run. Append `--expanded` to every benchmark command for the separate all-works comparison. That follow-up used Jina's original order only. Existing pools are never overwritten. Reports require every case and its matching pool hash.

```sh
trial=$(mktemp -d "${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}/trial-XXXXXXXX")
py=../knowledge-base/.venv/bin/python
mlx="$HOME/.omlx/bin/omlx-cluster-python"
"$py" -B -m knowgraph.benchmark freeze --folder "$trial"
"$py" -B -m knowgraph.benchmark controls --folder "$trial"
"$mlx" -B -m knowgraph.benchmark E --folder "$trial"
for order in original reverse shuffle
do
  "$mlx" -B -m knowgraph.benchmark F --folder "$trial" --order "$order"
done
"$py" -B -m knowgraph.benchmark report --folder "$trial"
```

Private outputs are in `benchmark` and `benchmark/pairs` beneath the study root. SHA-256 of each frozen `pools.json` was `d100a9e6f1d721d8661de837f87fbebb4981474f5bbab9baaae134968419c08f` for the retained questions and `ab59d47bc1ce32370e9dc3b8c4c1d62eb726e04e855c1fbbcced48fc9671dfd6` for the directional probes.
