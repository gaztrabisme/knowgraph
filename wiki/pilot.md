# M6 • Blind owner calibration

Owner • Project maintainer · Reviewed 2026-12-22 · [Pilot design](pilot-cases.md) · [Local judges](pilot-judge.md) · [Evaluation plan](evaluation.md)

**Owner grades are still pending.** Use this exercise to spot where local reviewers apply the relevance rubric differently. The pilot contains 50 synthetic questions with four candidates each. The 15 selected questions are separate from the [15 genuine reader questions](baseline.md) and the planned 300 reviewed cases. No pilot score establishes accuracy, translation equivalence or release readiness.

## Vietnamese sources and reading aids

**Current file on 2026-12-22.** Of 60 rows, 20 keep their original Vietnamese and 25 show a provisional match to a Vietnamese source. Fifteen retain the machine aid. Thirteen of those offer same-work context and two have no usable counterpart. The 25 matches include 23 with archived publication evidence and two traced only to a registry address. All 38 Vietnamese records located for non-Vietnamese inputs have a proxy cache in their history. No one has certified equivalence.

Use `$KG/pilot/review-vi-sources.html` for the same 15 questions and 60 passages. The questions are generated examples. The [alignment workflow](alignment.md) finds candidate excerpts in published Vietnamese texts. The page keeps the earlier Vietnamese questions, row identities, order and blind grading controls. The two previous files stay usable. Rate only the relevance of the **main passage**. You can grade without reading Chinese or checking translation quality.

| What the page shows | How to read it |
| --- | --- |
| **Nguyên văn tiếng Việt** | One of 20 original Vietnamese passages. The displayed wording is the original local slice. |
| **Trích bản Việt chính thức** or **Trích bản Việt lưu trong thư viện** | A local model proposed the correspondence to another language. The text comes verbatim from a Vietnamese source. A match is provisional until reviewed by a person. The first label requires a match against the archived publication after Unicode and whitespace normalization. The second means only the registered source and local text were verified. |
| **Bản dịch máy** | No sufficiently reliable Vietnamese match was established. This is the earlier machine reading aid. **Xem thêm đoạn cùng tác phẩm** opens separately verified context when available. The extra passage may cover only part of the requested material. Never grade it in place of the main passage. |

Expand **Nguồn và ấn bản** for the Vietnamese work, chapter, edition, publication address and archive status. The disclosure notes intermediary caches. Expand **Vị trí và mã kiểm tra tệp** for offsets and checksums. URLs appear as text so opening the page triggers no external requests. **Xem nguyên văn** displays the original English or Simplified Chinese. The location identifies an archived version. Current publication wording can differ.

```sh
KG="${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}"
py=../knowledge-base/.venv/bin/python
open "$KG/pilot/review-vi-sources.html"
```

Choose **0–3**, **Chưa rõ** to skip or **Đánh dấu** to revisit. Select **Lưu JSON** before closing. **Mở tệp** restores progress from any of the three views. **Xem điểm từ bản trước** locates items rated on earlier wording. The earlier grade stays separate until you rate that row again. Keep the export private.

To rebuild from verified local files or compare a complete export, use the corresponding command below. Use the actual download path if your browser added a suffix.

```sh
"$py" -B -m knowgraph.pilot_review --vi-sources
"$py" -B -m knowgraph.pilot_review --ratings "$HOME/Downloads/calibration-vi-sources-5d10b6d933ac.json"
```

The [display adapter](../knowgraph/review_sources.py) binds each displayed text and locator to the source-view digest. Replays reject mismatched evidence. The report groups grades under `comparisons_by_evidence` for original-language carryovers, earlier Vietnamese carryovers, native Vietnamese, provisional matches and machine aids. It separates machine-aid ratings made after opening additional context. The two judges graded the original evidence. Changes to wording can affect human judgments. Treat these comparisons as diagnostic. No export certifies a match or approves evidence.

## Vietnamese reading aid

Open `$KG/pilot/review-vi.html` to read all 15 questions and 60 passages in Vietnamese. The page keeps the original order and row identifiers. Ten questions and 40 passages have machine translations. The other five questions and 20 passages retain their original Vietnamese text.

1. Read the question and passage. **Bản dịch máy** marks a translation. **Nguyên văn tiếng Việt** marks the original Vietnamese. Use **Xem câu hỏi gốc** or expand the source disclosure to inspect an original when useful. The rating concerns relevance only. You can complete it without reading Chinese or verifying a translation.
2. Rate with **0–3** or choose **Chưa rõ** if the wording leaves you unsure. **Đánh dấu** keeps an item flagged for later. Scroll within long passages to reach the end.
3. Select **Lưu JSON** before closing. **Mở tệp** restores a matching export, including partial progress from the original page. Keep the download private. Resume a Vietnamese export on the Vietnamese page. Only a new grade or explicit skip moves an imported original-view rating into the Vietnamese session.
4. After all 60 rows have a grade or explicit skip, compare the saved file locally. Use the actual download path if the browser added a number. This compares owner ratings with model grades and grants no approval.

```sh
KG="${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}"
py=../knowledge-base/.venv/bin/python
open "$KG/pilot/review-vi.html"
"$py" -B -m knowgraph.pilot_review --ratings "$HOME/Downloads/calibration-vi-5d10b6d933ac.json"
```

The original and Vietnamese pages share a deck digest. The Vietnamese export also binds the reading aid by checksum and tracks ratings carried over from the original. The comparison reports these separately under `original_comparisons`. Flagged or skipped items are withheld. Machine translations can change perceived relevance, so keep this exercise separate from original-language accuracy measures. The page contains both languages. Keep it local.

To reproduce the Vietnamese view from the verified local translation files, use `"$py" -B -m knowgraph.pilot_review --vi`. The command checks both model reports, the original page, the 50-item translation packet and the complete 75-item Vietnamese map. It needs no translation service.

## Original-language option

After both [local reports](pilot-judge.md) pass validation, generate the file from the project checkout. The command reads existing reports without requesting inference. It refuses incomplete, stale or mismatched evidence.

```sh
KG="${KNOWGRAPH_HOME:-$HOME/Documents/Study/knowgraph-data}"
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.pilot_review
open "$KG/pilot/review.html"
```

1. Use Vietnamese or select **EN**. This changes the controls only. Review the exact passage and query. Expand the source details to check edition, work and chapter. Scroll inside longer passages.
2. Press **0** for irrelevant or wrong scope, **1** for a topical association, **2** for substantial partial evidence or **3** for sufficient direct evidence. A grade advances to the next passage. Use **Unsure** to withhold a grade, **Flag** to revisit it and the question numbers to navigate.
3. **Save JSON** before closing. The browser keeps progress in memory. Store the download privately. **Import** resumes a matching original export. A partial file can resume a session. Keep judge reports and the disagreement list closed until the grading pass is finished.
4. Once each item has a grade or explicit skip, compare the exported file. Replace the example path with the private download's actual path. The browser may append a number to repeat downloads. No scores become annotation votes or approvals.

```sh
"$py" -B -m knowgraph.pilot_review --ratings "$HOME/Downloads/calibration-5d10b6d933ac.json"
```

The [offline reviewer](../knowgraph/pilot_review.py) checks the deck digest, exact row membership, unique IDs, grade types and flags. It excludes unsure and flagged items from human comparisons. A reviewed item can still lack a model vote. Inspect paired and withheld counts for each comparison. Files stay under `$KG/pilot/` except for browser downloads. Keep this directory and all exports outside Git.

## How to read the results

- **Selection.** Choose one or two questions from each of nine groups, targeting seven complete agreements and eight difficult cases. When that split is impossible use the closest feasible count. Prefer disagreements across the 1/2 relevance boundary or on answerability, then missing votes, different grades on the same side and finally differences in wording, translation or authority flags. A case takes its most serious difference. Order questions and passages by separate deterministic hashes. The page omits votes, ranks, group labels and original IDs.
- **Agreement.** `agreement.json` separates all 200 pairs, each group and the selected subset. Exact means identical grades. Binary means both grades are below 2 or both are at least 2. The ordinal statistic is linearly weighted Cohen’s kappa with distance proportional to the absolute grade gap. It is undefined when expected disagreement is zero. Missing or invalid votes do not become grade 0. Matrices use increasing grades 0–3, Qwen rows and Nemo columns.
- **Follow-up.** `triage.json` records affected IDs and the primary issue for each disagreement. Review boundary conflicts against the source first, then missing evidence and lesser differences. Each `comparison-*.json` compares the human rows independently with each model's columns. Shared prompts, candidate selection, correlated passages and deliberate sampling of disagreements limit generalization. Keep any adjudication in the separate [human review process](annotations.md).

## Observed agreement on 2026-12-22

The [local run](pilot-judge.md) returned 200 valid Qwen grades and 184 valid Nemo grades. Four invalid Nemo cases left 16 pairs unscored. Among the 184 paired grades, 91 matched exactly (49.5%), 53 differed on the same side of the relevance threshold and 40 crossed it. Binary agreement was 144/184 (78.3%) and linear weighted kappa was 0.475. These statistics measure consistency between two reviewers.

The broader `boundary` triage count of 60 includes 20 additional pairs with differing answerability but matching binary relevance. Only the 40 grade crossings across 26 questions entered the [third opinion](tiebreak.md). That separate review has no effect on the calibration sample or the figures above.

Only three questions had complete agreement across every grade and attribute. All three entered the sample, along with 11 questions with relevance or answerability conflicts and one with missing grades. All nine groups contributed one or two questions. Two independent file builds yielded identical output. Both desktop and phone-width browser checks opened all 60 passages without grading or exporting private text. The [synthetic tests](../tests/test_pilot_review.py) cover withheld votes, invalid exports and file boundaries. Human comparison remains open.
