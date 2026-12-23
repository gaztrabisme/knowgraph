# M1 • Public source archive and visual retrieval

Owner • Project maintainer · Last reviewed 2026-12-22 · [Index](index.md) · [Historical sources](corpus.md) · [Plan](plan.md)

## Coverage through 2026-12-22

The current acquisition includes English, Vietnamese and Simplified Chinese. Approved sources are the three language sites at falundafa.org, the authored writings linked from their indexes or book contents, and associated images and print attachments. The older corpus audit describes additional historical scripts and editions outside today's scope.

Across the main inventory and the linked readers, **3,203 of 3,485 unique URLs** have archived files, representing 3,122 distinct SHA-256 values. Neither queue has pending entries. The 240 blocked Vietnamese URLs, four English 404s and 38 media catalog entries remain outside the archive.

The [crawler](../scripts/crawl.py) verified checksums against the September snapshot and later Vietnamese PDF retries. It also linked alternate Markdown from the May archive. The base pass ended at 23:40 local time on 2026-12-21 with **2,296 successful URLs out of 2,578** and no pending request in the main queue. There were 928 English, 352 Vietnamese and 1,016 Simplified Chinese successes, representing 2,215 distinct SHA-256 values. Of the successful responses, 1,098 came from archived files and 1,198 from this direct crawl. The main counts are in `acquisition/summary.json` under `KNOWGRAPH_HOME` (default `~/Documents/Study/knowgraph-data`).

| Historical resources with at least one archived URL | Book edition rows | Writing rows |
| --- | ---: | ---: |
| English | 64 / 64 | 54 / 54 |
| Vietnamese | 53 / 53 | 66 / 66 |
| Simplified Chinese | 51 / 51 | 45 / 45 |

This is URL coverage of the 2026-09-28 inventory. A cached file can be a shell or damaged extraction. Coverage of the current public websites remains open.

- **English and Simplified Chinese.** Direct entry-page requests succeeded. Additional editions, chapters and images are discovered as pages arrive. Four English targets returned HTTP 404, including three links classified as chapters and a DOC attachment. The remaining 38 catalog-only URLs point to media.
- **Vietnamese.** The crawler paused that host when robots requests timed out. After over an hour of cooldown, a single direct robots-only check also timed out at 00:17:01 local time on 2026-12-22. No retry or content request followed. The 240 blocked URLs comprise 6 entry pages, 112 images, 66 writing PDFs, 44 book PDFs and 12 book HTML pages. Other formats exist for all 119 historical book and writing rows. Of 66 writing HTML responses, 50 were short or shell pages. The [34 exact matches](recovery.csv) provide alternate Markdown to review. Sixteen short responses still lack that alternative. Check bodies against editions before promotion.
- **Provenance.** Some historical HTML came through a third-party proxy. `proxy_recorded` marks known cases. Older cache entries can lack final URL metadata. Current requests bypass environment proxies. Content hashes establish byte identity alone.

## Reproduce or resume

Run from the project root with Python 3.11+, Requests and Beautiful Soup installed. The crawler reads only the named archive inventories, public cache and Vietnamese teaching files. It writes a separate local archive. Leave the original crawler directories and live knowledge base untouched.

```sh
python -B scripts/crawl.py
python -B scripts/crawl.py --online --pause-origin vi.falundafa.org
```

The first command rechecks local hashes, merges available snapshots and discovers links offline. The second resumes pending downloads sequentially, consults robots per origin, spaces requests by at least 1.5 seconds and honors longer origin delays. `--limit N` bounds attempts in a run. Recheck robots before removing a pause. Use `--retry` only after reviewing failure reasons and cooldowns. Use `--refresh-index` for a fresh check of official entry pages. Network or parsing failures remain visible. Same-origin redirects must pass the scope checks. The main pass stops after eight link levels. Continuation for sequential image readers is separate. The crawler parses HTML without running site scripts and never downloads audio or video payloads.

| Acquisition output | Meaning |
| --- | --- |
| `manifest.jsonl` | One URL per line, language, kind, source-local work ID, title, edition, parent references, status and failure reason. Successful rows have a relative blob path, format, byte count and SHA-256. `derived_markdown` carries separate provenance and hash. |
| `historical-coverage.jsonl` | One historical edition or writing per row with URL alternatives, unresolved variants and review flags. |
| `text-review.jsonl` | Alternate Markdown and short HTML bodies (under 300 non-whitespace characters). This heuristic can flag genuine short works. |
| `media.jsonl` | Catalog of linked media URLs and video IDs. Counts can exceed distinct media URLs when language pages share assets. |
| `network.jsonl`, `robots/`, `cache-audit.jsonl` | Request outcomes, successful robots snapshots and cache validation issues. |

## Linked page readers

The Simplified Chinese readers for Hong Yin III–VI use HTML wrappers with one or more page images and first, previous and next links. The observed wrappers have no body text, total or last-page link. All 36 wrappers in the base archive (pages 1–9 per book) provided an explicit next link. Their print archives yielded 144, 152, 124 and 90 PDF pages, respectively. Print layout and script differences prevent assuming equivalence.

The one-shot continuation finished at 00:15:25 local time on 2026-12-22. All 907 additional URLs and the robots request returned HTTP 200. Replaying every link from the first wrapper through the terminal page found no gaps or missing page assets. The separate manifest includes four copied page-nine seeds, 450 new wrappers and 457 new images.

| Volume | Terminal wrapper | New wrappers | New images | All linked images | Terminal status |
| --- | ---: | ---: | ---: | ---: | --- |
| III | 125 | 116 | 123 | 141 | No next link |
| IV | 150 | 141 | 141 | 150 | No next link |
| V | 122 | 113 | 113 | 122 | No next link |
| VI | 89 | 80 | 80 | 89 | No next link |

Use this one-shot command to resume from the final verified wrappers. It reads original link targets only. It rejects redirects, cross-book links and unexpected image directories. It does not generate numbered URLs, install a schedule or alter the base inventory.

```sh
python -B -u scripts/crawl.py --continue-readers --online --limit 2400
```

A 2,400-attempt cap bounds each invocation. Under `acquisition/reader-pages/`, inspect `progress.json` for the last observed page in each volume, `manifest.jsonl` for next-page and unmatched links, and `network.jsonl` for per-request status. Each chain includes one copied seed. Repeated runs reuse verified files. Reader images remain unverified and separate from the main projection. The bounded run started at 23:41 local time on 2026-12-21. Its local log is `acquisition/reader-pages/run-20261221.log`.

### Reader-only visual review

The separate inventory digest is `fcfe17b3faa062c9e32e4ed983eefeeb9b29686e23d367c896109e02117ed78d`. The [offline importer](../knowgraph/acquisition.py) produced 457 image records and no text from the 454 wrappers. `reader_page` is the number in the original wrapper URL, which can differ from the filename or print page. `reader_url` and `url` identify the wrapper and image respectively. Neither image matches nor filenames establish a quotation.

The 2026-12-22 offline Apple GPU run embedded 457 images in 145 seconds. Replay reused all 457 entries. The sample query below returned volume V wrapper 83 and volume III wrappers 91 and 73, each with its original image URL and `verified=false`. An independent check replayed both manifests, including every linked page and image hash. Retrieval relevance and printed text still require human review.

The local projection already exists. Use the first Python command only when rebuilding into a fresh output directory. The index and query commands below work offline against the existing projection.

```sh
KG="${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}"
R="$KG/acquisition/reader-pages"
M="$KG/reader-candidates/images.jsonl"
V="$KG/visual/reader-images.sqlite"
python -m knowgraph.acquisition --archive "$R" --output "$KG/reader-candidates"
python -m knowgraph.visual index --manifest "$M" --acquisition "$R" --cache "$V" --batch-size 4
python -m knowgraph.visual query 'A printed page of poetry in Chinese calligraphy' -k 3 --manifest "$M" --acquisition "$R" --cache "$V"
```

## Candidate extraction and manual review

The [offline importer](../knowgraph/acquisition.py) reads one manifest snapshot and writes a fresh, private directory. Use an unused output path for a repeat extraction. To inspect an existing projection, use only the second command after setting the data home.

```sh
KG="${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}"
python -m knowgraph.acquisition --archive "$KG/acquisition" --output "$KG/candidates"
python -m knowgraph.acquisition --archive "$KG/acquisition" --output "$KG/candidates" --review 'meditation' --lang en --limit 3
```

- **Audit.** `audit.jsonl` records per-URL outcomes, skipped archive members, PDF warning counts, original edition references and the inventory hash. URL aliases and unlabelled editions retain provenance. Nested ZIPs are read in memory to one extra level with a combined 64 MiB expansion budget. Mac metadata forks are ignored. Legacy binary Word files stay in the archive. The importer executes no macros, converters or site scripts.
- **Text.** `passages.jsonl` contains unverified review candidates from HTML, text, Markdown, DOCX and PDF text layers. `source_sha256` identifies the UTF-8 document in `documents/`. Offsets count Unicode characters, with the end excluded. `raw_sha256` identifies the archived file. A ZIP member and one-based PDF page locate the source where relevant. The [splitter](../knowgraph/segment.py) preserves line breaks within stanzas and groups adjacent questions and responses. Headings and genres are heuristic labels. Hard-wrapped prose, short poems and shell pages still need visual inspection.
- **English inline glyphs.** The source uses 265 GIFs under `/hzpic/` in 804 places across 61 pages, without alternative text. One U+FFFC object marker preserves each position. `inline_glyphs` in the audit maps offsets to the original image URLs. The 250 affected passages include `missing_glyphs` counts. Treat their wording as incomplete. No characters are inferred from filenames. Individual glyphs are excluded from visual search.
- **Script boundary.** Keep the original bytes of the permitted sites. If OpenCC’s script check would change a passage, omit it and retain only hash and offset evidence for that span. In a mixed unit the document replaces the withheld span with equal-length spaces and records the original extraction hash. Each neighboring slice stays exact. No converted text is published. The check may exclude valid names or ambiguous forms. It provides no script guarantee for pixels.
- **Review.** `--review` performs a case-insensitive phrase match with normalized whitespace and checks raw bytes, citation identity, document hash and exact offsets. Each result has `verified=false` and `purpose=review_only`. No import or review writes to the live knowledge base, study collection or reader memory. Inspect raw context and edition before any future promotion. Alternate May Markdown is tracked separately in the audit.

## Base projection checks

The [tests](../tests/test_acquisition.py) cover nested archive limits, refusal of unsafe paths, checksum changes, script withholding and read-only review. A second reviewer replayed all 11,579 document hashes, exact offsets, 13,075 withheld spans and 804 object markers. The final `acquisition/manifest.jsonl` SHA-256 recorded in `candidates/audit.jsonl` is `232c4d727da7d53eb531826486959f057cef1dee69cfade936ad85595efd1afc`.

| Candidate text | English | Vietnamese | Simplified Chinese | Total |
| --- | ---: | ---: | ---: | ---: |
| All passages | 37,344 | 16,435 | 68,046 | 121,825 |
| Labeled question or answer | 5,625 | 3,723 | 25,327 | 34,675 |
| Labeled verse | 1,345 | 1,604 | 2,741 | 5,690 |
| Withheld before publication to the review directory | 13 | 1,064 | 11,998 | 13,075 |

The 1,226 text-bearing records and 919 image-only records include material for review. The 433 skipped URLs comprise 282 failed, blocked or catalog-only entries, 12 indexes, 102 ZIPs with no supported member, one chapter entirely held by the script check, and 36 image-only HTML wrappers. Seven URLs had PDF parser warnings, including page-tree errors. Check these against the originals before relying on page coverage. A local English phrase test returned three cited, unverified hits and changed no study data.

## Visual route

The [visual CLI](../knowgraph/visual.py) embeds local images and textless PDF pages from `candidates/images.jsonl` using EmbeddingGemma 2, without OCR. It omits common site navigation paths. A textless page may be blank or malformed. It checks asset paths, byte and pixel limits, source hashes and normalized 768-dimensional vectors. The SQLite cache retains only vectors and keys for model revision, preprocessing, content hash and page or member locator. Query results remain explicitly unverified visual leads. They cannot satisfy quote verification or certify an edge.

```sh
python -m knowgraph.visual index --limit 10
python -m knowgraph.visual query 'A seated meditation exercise' -k 3
```

Defaults use `candidates/images.jsonl`, `acquisition/` and `visual/images.sqlite` under the data home. Override with `--manifest`, `--acquisition` and `--cache`. A local CPU check on 2026-12-21 indexed three exercise figures and reused all three on replay. The full base projection has 918 raw image references and 484 textless PDF pages. After excluding 265 glyphs and 51 site assets, Apple GPU replay reused all 1,086 eligible references, representing 1,018 distinct vector keys. The example query returned three image leads with `verified=false`. Reproduce the CPU check with `--manifest "$HOME/Documents/Study/knowgraph-data/visual/image-smoke.jsonl"` on each command. This checked the data path only. Relevance needs a separate labeled test.
