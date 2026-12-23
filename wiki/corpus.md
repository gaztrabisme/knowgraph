# Falun Dafa corpus provenance and recovery

Owner • Project maintainer · Last reviewed 2026-12-21 · [Index](index.md) · [Stack](stack.md) · [Baseline](baseline.md) · [Plan](plan.md)

**The default search covers Zhuan Falun alone.** The supporting texts survive locally in several forms. Start with the extracted files and trace the selected passages back to cached inputs. No crawler, ingest or promotion ran during this inspection. Counts below were checked on 2026-12-21.

## Two independent acquisition paths

### Vietnamese Markdown from 2026-05-04

Under `~/Documents/Study/Falun/`, all 148 Markdown files in `teachings/vi/` carry that crawl date plus title, URL, language, category and content type. The sibling `teachings/en/` and `teachings/zh/` directories contain no files.

| Program | Source and surviving output |
| --- | --- |
| `crawl_falundafa.py` | HTML at `vi.falundafa.org` → 11 files from `book/zfl_2024_html/` (Lunyu, nine lectures and glossary) plus 80 other book, lecture and conference files. |
| `crawl_minghui_jw.py` | Articles at `vn.minghui.org` → 51 files in `jingwen/`. |
| `extract_hongyin.py` | Vietnamese PDF volumes → six files in `hongyin/`. |

**Recovery lead.** Of the 50 Vietnamese web shells skipped in the later registry, 34 have an exact source URL match to nonempty May `jingwen` bodies. Join `works.json` → `manifest_output_id` → September `final_plan.json` output ID → `source_url` → May front matter. Review these 34 first. The URL cannot establish completeness, identical revision or translation accuracy. The HTML extractor selects headings and paragraphs and strips inline spacing. Keep other writing and personal folders outside the source set.

The [recovery worksheet](recovery.csv) lists one row per skipped Vietnamese work. For the 34 `review` rows, resolve `source_file` under `~/Documents/Study/Falun/` and verify its SHA-256 before review. The 16 `missing` rows have no exact URL match in this join. Other copies may exist. Rebuild the worksheet after a source revision.

### Multilingual archive from 2026-09-28

Use `~/Documents/Codex/2026-09-28/i-x20/` as the base for these records.

- **Inventory.** `work/archive.py` targets book and recent-writing indexes on the en, vi, gb and big5 Falun Dafa sites. `work/inventory.json` records eight pages, 200 book entries and 210 writing entries across languages. Editions and layouts produce multiple files per work.
- **Surviving inputs.** All 467 successful paths in `work/staged_sources.json` matched their SHA-256 values under `work/cache/downloads/` (299 HTML, 149 ZIP, 19 PDF). Forty final URLs record `r.jina.ai`. The script routes Vietnamese HTML through that external service. Reuse cached bytes offline and preserve both URL fields where present.
- **Gaps.** Nine failed Vietnamese Hồng Ngâm URLs match all nine successful retries in `../knowledge-base/data/philosophy/phase-b/hong-ngam-retry.json`. The nine PDFs in that checkout’s `data/philosophy-sources/hong-ngam/` passed their hashes. Six feed included editions.
- **Historical builds.** `work/build_archive.py` and `work/finalize_archive.py` describe assembly and packaging. `work/final_plan.json` and `work/build_results.json` agree on 616 output IDs (259 book PDFs, 210 writings and 147 print variants). The results report 24,954 pages. Zero of the 616 output paths resolve there today. The registry’s expected `~/Documents/books/falun-dafa-pdf-archive/` is also absent. No relocated package surfaced in the local name search. The May Markdown directory is a separate source.

## What reached the knowledge base

Paths here refer to `../knowledge-base/` at HEAD `d861195`. Inspect `scripts/ingest_philosophy.py`, `scripts/build_philosophy_selection.py` and `scripts/ingest_philosophy_b.py` before any rebuild. The archive paths they expect are stale.

- **Registry.** `data/philosophy/works.json` lists Zhuan Falun, 50 other book records and 67 writings. Of 118 works, 106 have included material. All 353 included language records have both Markdown and JSON under `data/{markdown,chunks}/philosophy/`, totaling 50,594 children. Only six of 353 original `file` paths resolve. All 346 archive paths match historical build entries by relative path.
- **Provenance.** Zhuan Falun uses the August 2018 US/UK English translation, the archive’s primary Vietnamese edition and a Simplified Chinese four-up layout. The Traditional PDF failed text checks. The Traditional text is OpenCC `s2t` from Simplified, one of 31 derived Hant records. Label conversions explicitly. Never treat them as independent printed witnesses. See `wiki/decisions.md` in the knowledge base.
- **Gaps.** The current registry’s 57 skips comprise 50 Vietnamese and one English web shell plus five Simplified and one Traditional Chinese extraction failures. The older wiki’s 52 Vietnamese shell count differs. Only four supporting works flag VI, EN and at least one Chinese version as aligned at section level. Inspect Collected Teachings volumes I or IX first, where both Chinese versions are present without a derivation flag. Verify passage boundaries independently.

## What search serves on 2026-12-21

The project coordinator’s read-only Qdrant payload scan found no alias to the candidate. `knowledge_base/philosophy/search.py` defaults to `philosophy`.

| Collection | Points | Scope |
| --- | ---: | --- |
| `philosophy` | 6,904 | Zhuan Falun only. EN 824, VI 1,772, Hans 2,008 and Hant 2,300. Every Hant point is derived. |
| `philosophy_b` | 52,122 | 110 work IDs. All 106 included registry works plus three Tao Te Ching translations and Original Library. |

The 2026-10-01 entry in `wiki/log.md` recorded 8,432 live points. The 2026-12-12 commit `d861195` removed the four legacy works from the default index. The candidate still includes them. The October `data/bench/gate-philosophy-b.md` records failed unfiltered retrieval, 52/79 sanity hits and only 45/50 identical technical rankings. Keep the candidate isolated.

**Stage 0 proposal.** Test the main text against the default search separately. For supporting questions, build an isolated sample from reviewed editions with source hashes and verified Chinese spans. Keep the complete [15-query scorecard](baseline.md) fixed. Report unavailable coverage as a miss and separate it from ranking errors. Recheck this page after any archive recovery, registry revision or collection switch.
