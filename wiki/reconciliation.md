# M6 • Source gap reconciliation

Owner • Project maintainer · Last reviewed 2026-12-22 · [Index](index.md) · [Archive](acquisition.md) · [Initial worksheet](recovery.csv)

**Six of 16 Vietnamese shells now have local review leads.** Ten remain unresolved. The four English 404s all have a documented disposition. No URL, text, translation or edition was promoted into study search. The base and reader snapshots are unchanged.

## Evidence and remaining checks

The Vietnamese origin timed out on a single direct robots request at 07:01:57 local time on 2026-12-22. No retry, proxy, redirect or content request followed. The September writing inventory links all 16 shell URLs to PDF alternatives on that blocked host.

- One shell has an archived PDF with the same historical work ID and exact article URL as its parent. Check its edition and full text against the official publication.
- Five other titles match standalone lines followed within 24 lines by the full historical date on the same or following page of a Vietnamese Hồng Ngâm IV PDF. The two archived editions yield eight line matches on seven distinct title pages. One page repeats a title. Inspect the heading, complete poem and date in context. A title and date cannot establish equivalent wording.
- The ten remaining rows lack either kind of lead in this check. The [34 earlier Markdown matches](corpus.md) remain separate. Combined, 40 of the 50 shells have some review evidence.
- Two failed English links point to exact named anchors in their archived parent pages. One relative navigation URL shares its filename with the archived books index. One missing DOC has a same-work HTML lecture at the referring URL. Preserve the original failures. Full DOC equivalence remains untested.

## Offline replay

The [reconciliation script](../scripts/reconcile.py) pins the base manifest digest, checks local file hashes and joins the worksheet to the archived writing inventory. It reads only public source material. No search or network service is required. The owner-only queue contains source locators, hashes, dates and review flags without passages. The default location is `$KNOWGRAPH_HOME/reconciliation/` under the [data home](acquisition.md). Inspect `queue.jsonl` and `summary.json` there. Use a fresh directory for a repeat run.

```sh
KG="${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}"
python -B scripts/reconcile.py --output "$KG/reconciliation-replay"
cmp "$KG/reconciliation/queue.jsonl" "$KG/reconciliation-replay/queue.jsonl"
cmp "$KG/reconciliation/summary.json" "$KG/reconciliation-replay/summary.json"
```

Two runs produced byte-identical results. The [fixture tests](../tests/test_reconcile.py) cover strict title and date matching, unsupported links, hash and symlink failures, and refusing changed manifests.
