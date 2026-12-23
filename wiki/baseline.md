# What the current study search can prove

Owner • Project maintainer · Last reviewed 2026-12-21 · [Index](index.md) · [Plan](plan.md) · [Source catalog](sources.md)

## Local observations on 2026-12-21

Read-only inspection of `../knowledge-base` at HEAD `d861195` with local changes including `knowledge_base/config.py`. Paths below are relative to that checkout. The [offline diagnostic](ranking.md) is separate from the proposed study trial.

- **Host.** `sysctl` reports Apple M3 Max and 96 GiB unified memory. `command -v goose` found no executable on this shell’s PATH. Check the runtime and available headroom under load before timing.
- **Coverage.** Among 118 records in `data/philosophy/works.json`, 56 mark EN, VI, zh-Hans and zh-Hant as `included`. Three more include EN, VI and zh-Hant only. The [live collection](corpus.md) contains only Zhuan Falun. Passage alignment still needs verification.
- **Granularity.** The four files `data/chunks/philosophy/zhuan-falun.{en,vi,zh-Hans,zh-Hant}.json` share ten distinct `section_key` values. Their child counts differ (824, 1,772, 2,008 and 2,300 respectively). No child or child metadata contains a populated `aligned_group_id`. Pairing by position would be unreliable.
- **Retrieval.** In `knowledge_base/philosophy/search.py`, `_attach_parallels` retrieves up to two vector neighbors per other work and language within a section. Treat them as candidates. In `knowledge_base/server.py`, `read_chunk` can open philosophy JSON by chunk ID and `get_chapter` can open philosophy Markdown by slug and section. Verify each expected passage against full text and edition.
- **Routing.** The philosophy `EMBEDDING_MODEL` is Jina v5 text-small retrieval. `_ranker_for` sends all-ASCII input to Ettin and other input to BGE v2-m3. Compare an unaccented Vietnamese query with its accented form. Benchmark this existing path before testing the proposed EmbeddingGemma 2 and BGE pairing in isolation ([S §2](raw/2026-12-21/study_partner_v1_spec.md)). Changing retrieval and alignment together would obscure the cause of misses.
- **Historical results.** `data/philosophy/eval.jsonl` retains 22 cases. The default-file check in `scripts/eval_philosophy.py::_load_eval_rows` requires 60 and rejects the current count. The older `data/philosophy/eval-final.txt` reports recall@10 across 60 cases. Neither establishes top-three performance with verified Chinese anchors.

## Proposed Stage 0 scorecard

Keep 15 genuine questions out of model selection. Start with 10 VI and 5 EN across the main work and supporting texts. Before viewing answers, have an authorized bilingual reviewer independent of the implementer identify and judge five subtle VI↔ZH cases within the ten VI queries. Record the approved Chinese edition and anchor IDs in advance.

Run the same questions against both collections and report the main-text subset separately. Mark unsupported works as coverage misses in the default run. Use the isolated expanded collection for the full 15-question acceptance decision. Never remove an uncovered question from that denominator. Record the collection and model versions under each `config_id`.

One row per query per configuration

```text
run_id,config_id,query_id,lang,subtle_vi_zh,work_id,edition,expected_passage_id,expected_zh_ids,top3_ids,matched_rank,returned_zh_ids,anchor_verified,hit,miss_reason
```

Score one hit only when the expected passage ranks 1–3 and that same result supplies the independently verified Chinese anchor for the chosen edition. Missing or ambiguous evidence scores zero. Under [R §4](raw/2026-12-21/study_partner_product_roadmap.md), 13/15 clears the overall threshold. At 12/15, stop and diagnose. Separately, if EmbeddingGemma 2 with BGE misses **over 20%** of the subtle VI↔ZH subset (at least 2/5), benchmark Jina before proceeding, even at 13/15 overall.

Run guardrails separately. Probe a wrong-edition quote, an unrelated same-section match and a personal note posing as primary evidence. Each must be withheld. Record warm turn-2+ model time to first token (target under five seconds) separately from submission to first verified display, including retries. Keep unverified output hidden.
