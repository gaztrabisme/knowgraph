# Experimental sentence reader

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Alignment](sentence-alignment.md) · [Audit](sentence-audit.md) · [Edition recovery](edition-recovery.md)

## Open the experiment

For a first lookup, open `$KNOWGRAPH_HOME/sentences/index.html` locally. The default data home is `~/Documents/Study/knowgraph-data`. Keep the directory tree intact. The existing [passage reader](parallel-reader.md) and linked pilot remain unchanged. Their evidence and grades are separate. Use the passage reader for context or to check links unique to that release.

1. Search by work title, exact passage ID or full sentence ID. Vietnamese title searches accept unaccented input. Choose the language to read first. **Đã tìm lại bản Việt** filters to 39 works with a recovered text. **Trích đoạn bổ sung** opens the separate archive lead.
2. Navigate by chapter, sentence or line, search within the work and use **Trước** or **Tiếp**. Up to 40 search hits appear. Narrow the query for more detail. Toggle the other languages to compare columns or read one text at a time.
3. **Đọc trong đoạn gốc** highlights the relevant part of its original passage. If the passage cuts a sentence short, the main card displays only that clip. Short clips suppress targets. **Mở câu đầy đủ** explicitly switches to the complete source unit and its own proposals. A unit may also be a heading, a verse line or a bounded fragment.
4. **Đọc liền bản tiếng Việt đã tìm lại** opens a continuous saved body. Select a sentence to inspect the proposed links. **Nguồn và mã câu** provides the publication, chapter, source hash and Unicode character offsets. The linked PDF, May capture and anthology alternatives are labeled separately.
5. **Khác ấn phẩm** means a possible partial overlap across distinct publications with a corroborated event date. The target can be opened under its original work. When no candidate exists, **Đọc từ đầu ấn bản này** goes to the first eligible sentence of the same work. It makes no claim of corresponding position.

## Read-only pilot companion

Open `$KNOWGRAPH_HOME/sentences/pilot.html` to navigate the 15 Vietnamese questions and four numbered excerpts per question in their original order. Each preview is labeled by source type. Select a card to open the full original passage in a separate tab, with the current sentence highlighted. **Đóng để về câu hỏi** returns to the companion. The page contains no model votes, scoring controls or ratings. Continue any existing grade history in the [linked pilot](parallel-reader.md). It cannot track independent consultation of the sentence reader.

Across the same 60 original IDs, the earlier reader offered candidates in both other languages for 28, one language for 24 and neither for eight. The sentence reader offers both for 50, one for eight and neither for two. Each language counts once if any eligible clip has a direct candidate. A candidate can cover only part of a passage.

## Why start here

At least one candidate appeared for 53,709 of 72,566 original passage and language requests, up from 38,115. The [independent audit](sentence-audit.md) found character precision of 95.64% and recall of 61.09% on 24 provisional Vietnamese references. Both improved, but 22 references had only partial overlap and two had none. These diagnostics support a first lookup. They cannot establish equivalent meaning. The earlier reader still covers 1,771 requests without sentence-level proposals.

## Scope and replay

The reader exposes only direct machine suggestions from the checked sentence view. It shows no automatic translations, model grades or study history. An uncertain, missing or suppressed slot has no candidate. An alternative edition remains an alternative even when a proposed sentence appears plausible. The reading controls never record grades or approve links.

From the project root, after [edition recovery](edition-recovery.md), [alignment](sentence-alignment.md) and the [independent release checks](sentence-audit.md), use the following command.

```sh
PYTHONPATH=.venv/site-packages ../knowledge-base/.venv/bin/python -B -m knowgraph.sentence_reader
```

The generator requests the guarded release APIs. It checks source slices, clip boundaries, slot outcomes and cross-publication dates. A separate digest directory contains one page per work. Each page holds only escaped local data and hash-authorized inline code. No server or internet access is needed. Read `sentences/reader.json` privately to verify the work-page digests. A missing or changed release snapshot blocks a rebuild.
