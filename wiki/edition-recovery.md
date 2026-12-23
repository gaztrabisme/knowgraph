# Missing editions and alternate witnesses

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Earlier worksheet](recovery.csv) · [Source archive](corpus.md) · [Prior checks](reconciliation.md)

## Recovery inventory

The [offline verifier](../knowgraph/edition_recovery.py) recovered **39 Vietnamese texts** totaling 281,711 Unicode characters. They live in a separate [sentence experiment](sentence-alignment.md). The original study index, passage reader, pilot and labels remain unchanged.

| Local evidence | Recovered | Scope |
| --- | ---: | --- |
| May Markdown | 33 of 34 leads | 27 signed writings, four lectures with opening dates and two Vietnamese meaning sections from bilingual pages |
| Direct PDF attachment | 1 | A two-page publication linked from its own article URL, with title, closing signature and date |
| Hồng Ngâm IV | 5 | Alternate Vietnamese meaning sections with matching poem titles and historical dates. The standalone wording remains unverified. |
| No usable body | 0 of 11 | One May copy contains navigation and notices. Ten other shells have no verified body. |

**Registry coverage.** Of 118 registered works, 106 originally had included records in scope. Four of the 12 absent works now have Vietnamese text. The other eight remain missing. Eight of ten works previously registered in one language gained a second language, including five anthology alternatives.

**Readable coverage.** Seven of the 91 included Simplified Chinese editions had no passage that passed strict script screening. This left 16 single-language works in the original reader. Thirteen of them gained Vietnamese, including five extra cases whose Chinese text was entirely withheld. The four newly readable lectures add four single-language works. The resulting 110 works comprise 77 with three languages, 26 with two and seven with one. English is visible for 104 works, Vietnamese for 102 and Simplified Chinese for 84. These counts measure availability. They cannot establish translation quality or matching quality.

- The newly readable standalone lectures concern New York 2019, the 2018 media conference, Washington DC 2018 and the New York anniversary conference in 2017. Eight earlier standalone conference records from 2012–2016 still lack verified text.
- *On the General Election* and *Creating Anew* gained Vietnamese meaning sections. *On Dafa* gained its linked PDF. The anthology alternatives concern *Tian Guo Marching Band*, *Still So Arrogant and Reckless*, *The Red Demon Is Incinerated While Adamantine Ones Are Tempered*, *Righteous Thoughts* and *To Choose*.
- *Hong Yin III* remains Vietnamese-only in this projection. Its English source is a shell. The standalone dance lecture also remains Vietnamese-only under its own work ID. *Congratulations to the Taiwan Fa Conference* is English-only after script screening. Possible direct overlaps with collected volumes keep both publications separate.
- Five skipped Simplified Chinese poetry editions remain held. The registry extraction checks and local ZIP/PDF replay found script problems or severely garbled text. No OCR, script conversion, Traditional Chinese or guessed reconstruction was used.
- A 781-character Vietnamese excerpt from a 1997 lecture matches exact offsets in the May Markdown and the September archival capture. Its proxy history is disclosed. It appears separately in the reader and contributes no sentence links or recovered-edition count.

## Evidence and replay

The recovery joins the pinned registry, output plan, staged sources, manifest, worksheet and [reconciliation queue](reconciliation.md). May candidates must have matching source URLs, language, headings, article identity, dated markers, publication footer and pinned bytes. One article has a historical same-host redirect. Both addresses are retained. The extraction strips surrounding whitespace on nonempty lines, preserves the selected body in order, excludes navigation and later commentary, and isolates meaning sections from other scripts. The result has its own SHA-256 and offsets. Captures can lose inline spacing or original formatting. A date in the source catalog can differ from a signature date. Treat the saved body as a local edition pending review.

For *A Greeting to the South America Fa Conference*, the signature gives day 8 and the catalog gives day 11 in October 2016. The signed body and catalog date remain separate. The poem check requires a standalone title in the phonetic section, a distinct meaning section, nearby matching day, month and year, and a bounded span ending at the date. It uses the named anthology as the cited publication. The five alternatives must stay distinct from text fetched at the skipped URLs. No text was fetched in this pass. The [07:01 robots timeout](reconciliation.md) remains the most recent check in this work.

From this source checkout, with the original local archives and the three earlier pilot files present, run the following offline.

```sh
PYTHONPATH=.venv/site-packages ../knowledge-base/.venv/bin/python -B -m knowgraph.edition_recovery
```

Inspect `$KNOWGRAPH_HOME/sentences/recovery/` privately. The 50 rows of `editions.json` distinguish available and held Vietnamese entries. Each available body is named by its SHA-256. Markdown source paths resolve under `~/Documents/Study/Falun/` and PDF paths under `$KNOWGRAPH_HOME/acquisition/`. The separate `inventory.json` covers all 118 works, the other held language records and the archive excerpt. Two runs produced identical digests beginning `dfa7af4e1a16` and `13579ace094a`, respectively. The independent reviewer reproduced all 39 bodies and all 11 holds. Changed evidence requires separate review before a new snapshot.
