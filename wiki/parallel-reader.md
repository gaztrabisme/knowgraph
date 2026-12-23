# Offline multilingual reader

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Independent checks](parallel-audit.md) · [Blind review](pilot.md)

## Open the library

Open `$KNOWGRAPH_HOME/alignment/index.html` in a browser. The default home is `~/Documents/Study/knowgraph-data`. Keep the library, its `books` directory and the sibling `pilot` folder together. Everything opens from disk. The reader does not need a server, model, account or internet connection.

- Search by title in Vietnamese, English or Simplified Chinese. Vietnamese searches accept omitted accents. Paste an exact passage ID to jump straight to the passage, even if a different language filter was selected.
- Choose a language on the work card. In a work, navigate by chapter and passage, search its text or use **Trước** and **Tiếp** in reading order. These controls skip script exclusions. Search lists the first 40 results. Refine the search to see a narrower set.
- Choose **Chọn làm bản chính** under a candidate to see the direct links from that passage. Hide extra languages with the language buttons. Narrow displays stack the columns. **Nguồn và mã đoạn** shows work, edition, chapter, passage ID, Unicode character offsets, source digest and any group ID.
- **Đề xuất** is a machine suggestion. **Khớp một phần** can involve multiple passages or nearby boundaries. Each column quotes the saved edition. A group helps navigation and can include indirect neighbors. Only direct candidates appear. Neither a link nor a group certifies equivalence.
- **Chưa rõ**, **Tạm ẩn** and **Chưa có bản** explain why the reader has no candidate. **Đọc từ đầu ấn bản này** starts that edition at its first eligible passage when available. It makes no claim about the corresponding location.

## Return to the linked pilot

Open `$KNOWGRAPH_HOME/pilot/review-vi-linked.html`. **Đối chiếu đoạn gốc** opens the exact original passage in a separate tab. Close it to resume grading. The [Vietnamese aid](alignment.md) on the main card can use a different excerpt, a different edition or a machine translation. Grade relevance to the question. Links can help you check context. They do not replace the card or validate wording.

**Mở tệp** accepts earlier private downloads. **Lưu JSON** writes `calibration-vi-linked-<deck prefix>.json`. Keep that download private. A previous grade keeps its original evidence until graded again. The linked format adds a digest of the work pages and the IDs whose link was activated before grading. This records the page action only. It cannot tell whether someone read a tab, opened a copied address, or consulted the library separately. Save before closing. A different reader digest blocks resume.

Use the existing [local comparison command](pilot.md) with `--ratings` and a complete export. It verifies the deck and the work files reached by the pilot. Groups ending in `_parallel` identify link-assisted judgments separately for each evidence type. Flags and skips remain withheld. No import or comparison approves labels.

## Rebuild and verify

From the project root with the [local environment](../README.md) ready, run the following after preparing the checked combined sidecar, quarantine and original Vietnamese source page.

```sh
PYTHONPATH=.venv/site-packages ../knowledge-base/.venv/bin/python -B -m knowgraph.parallel_reader
```

The generator requires the release view. It checks the original deck and every pilot locator, excludes ineligible sources and rejects inconsistent targets. It writes a compact catalog and one page per work under a content-addressed directory. The private `alignment/reader.json` lists per-file SHA-256 values and aggregate counts. Each page uses escaped data, hashed inline code and a network-denying content security policy. Older pilot files stay unchanged. Preserve the exact linked snapshot if further revisions are needed for earlier assisted grades.

## Release evidence

The checked snapshot contains 106 works with eligible text in Vietnamese for 63, English for 104 and Simplified Chinese for 84. The reader includes 34,701 of 36,283 source passages. The 1,582 script exclusions contribute neither text nor IDs to the catalog. The catalog uses 1.8 MiB and the largest work uses 4.4 MiB.

Each eligible passage has two possible target languages. Of 69,402 slots, 20,960 have a proposed link, 17,155 have partial links, 28,615 are uncertain, 2,659 lack an edition and 13 are withheld. The 13 include nine script holds and four directions of two quarantined pairs. Some slots link to more than one passage. The resulting 44,444 direct links represent 22,222 reciprocal pairs. These counts measure availability. They cannot establish accuracy.

All 60 deep links passed independent source and browser checks. Of the 60 originals, 28 have candidates in both other languages, 24 in just one and eight in neither. Seven of the eight are Vietnamese and one is English. The original remains readable even when both target columns show no direct candidate. Earlier Vietnamese aids come from a separate [pilot comparison](alignment.md) with its own edition and boundary checks.

Offline Chromium also passed navigation and layout checks at 1,280, 1,152, 390 and 320 pixels. Synthetic exercises covered earlier imports, stale snapshot rejection, reopening, regrading and separate comparison groups. No real owner ratings were submitted. The three earlier pages regenerated byte for byte.
