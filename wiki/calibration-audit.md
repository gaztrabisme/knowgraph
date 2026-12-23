# Independent sentence calibration audit

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Alignment evidence](sentence-audit.md)

## Rules frozen at 12:20 local, before receipt of the packet or any votes

Check 36 public pairs, 12 for each of EN↔VI, EN↔Simplified Chinese and VI↔Simplified Chinese, plus six synthetic controls. Reconstruct the public text from exact archived source revisions and offsets. Check prior exclusions, reciprocal links, ambiguous controls and record separation. The outbound allowlist is the blinded array of opaque IDs and two excerpts, plus the rubric. Keep the answer key, metadata, ratings, paths and study history local.

Each lane must return a single JSON object with exactly the 42 distinct IDs and one literal code per ID. Reject duplicate, missing, unexpected and malformed fields. A lane qualifies only after all six control decisions are correct. Raw reporting includes every structurally valid lane, including control failures. Qualified reporting excludes failed lanes. Only unanimous F, P or D from all three eligible lanes yields a provisional decision. U, disagreement or a failed or absent lane holds the pair. Never infer a missing answer or resolve conflicts by majority.

Report unweighted pairwise Cohen’s kappa and observed agreement with U as a separate nominal category. Show F/P/D-only sensitivity with its own denominator. Keep three-way agreement including U distinct from unanimous substantive decisions. Break results down by language pair and relation shape. Use 95% Wilson intervals for proportions and a deterministic 2,000-resample pair bootstrap for overall pairwise kappa, omitting undefined replicates. Undefined comparisons stay unavailable. Controls never enter study metrics.

Before resolving outcomes, record deterministic rule-based checks for numeral changes, unmatched question structure and large length differences. Review these flags separately among disagreements and unanimous decisions. They are screening signals, never judgments of translation quality. Small nonrandom samples and shared publications limit the intervals. No automated vote creates a human label or certifies alignment.

## Evidence boundary and replay

The independent source audit bound 72 distinct public units to 36 distinct reciprocal blocks from 38 works in the pinned sentence release. The private reconstruction excluded 8,787 earlier passage IDs and their normalized unit text. The sample has 29 one-to-one examples, three one-to-many, three many-to-one and one many-to-many. It intentionally includes unusual cases. Seven split examples, six previously unlinked slots, six marginal cases, two cross-publication comparisons and two recovered examples supplement 13 ordinary pairs.

The two outbound files passed a strict byte and field check. The 12,237-byte blinded array has SHA-256 `cf45f6971503abe4cb7df3c9a778369c9d591dcdd61664a59a489a53885643e1`. The 1,086-byte rubric has SHA-256 `6c78f2f18a7ef3ca3f895e7b63804b18ce991115ed72a152bd85018d1d69fbbf`. Each item contains only an opaque 16-hex-character ID and its two strings. Controls came from a reviewed synthetic fixture. The local answer key and source locators are separate. No reader questions, review choices or retrieval scores entered the packet.

Run `python -B -m knowgraph.calibration_audit attest` from the project environment to check the pinned release and repeat source reconstruction. Use `inspect` for a provisional count or `verify` to replay the sealed report against local votes, provider receipts and the pre-vote rules. These commands never invoke a model. The run records, original vote files and protected `audit/report.json` are under `~/Documents/Study/knowgraph-data/calibration/`. The report separates raw and qualified comparisons, breakdowns by language, relation and selection group, plus the private triage list.

The oMLX audit reconstructed the seven six-item Qwen4 requests and checked each answer map, strict schema, model, settings identity and provenance trace. No raw server responses are retained for independent reconstruction of their response hashes. The two external lanes rely on the coordinator’s verified MCP run identities and a local byte-for-byte import. This audit was performed offline without an Unbound model call.

## Results · 2026-12-22

Qwen4, BPPC `nemochonk-nano-95b` (MCP `run-3ff75b8e76f0`) and `claude-sonnet-5-6` (MCP `run-e715e3eb72dd`) each returned all 42 IDs and passed 6/6 controls. No U votes occurred. Raw and qualified results therefore coincide. Three-way agreement was 35/36, 97.2% with a 95% Wilson interval of 85.8–99.5%. The report digest is `4da4533249a23588ee4bc6db64cd009b4cc5d9a895e7e3ea890e503f1d55b3e8`.

| Comparison | Agreement | κ | Bootstrap 95% |
| --- | ---: | ---: | ---: |
| Qwen4 and BPPC | 36/36 | 1.000 | 1.000–1.000 |
| Qwen4 and Sonnet | 35/36 | 0.945 | 0.797–1.000 |
| BPPC and Sonnet | 35/36 | 0.945 | 0.797–1.000 |

| Direct pairs | Full | Partial | Different | Held |
| --- | ---: | ---: | ---: | ---: |
| All | 22 | 11 | 2 | 1 |
| EN ↔ VI | 7 | 3 | 1 | 1 |
| EN ↔ Simplified Chinese | 6 | 6 | 0 | 0 |
| VI ↔ Simplified Chinese | 9 | 2 | 1 | 0 |
| One to one | 21 | 7 | 0 | 1 |
| One to many | 0 | 2 | 1 | 0 |
| Many to one | 0 | 2 | 1 | 0 |
| Many to many | 1 | 0 | 0 | 0 |

**Two individual edges need review before another alignment release.** Both unanimous D decisions concern split or merged blocks, one EN→VI one-to-many and one VI→Simplified Chinese many-to-one. A missing clause in one direct pair can appear in its neighbor. Keep the broader blocks unresolved. Inspect the ordered union of both sides, surrounding sentence boundaries, question structure, source edition, exact offsets and each reciprocal link. Preserve the distinction between an unrelated edge and a plausible aggregate match. Recheck dependent windows and replay the existing character and semantic checks before any release change. The one ordinary EN↔VI full-versus-partial disagreement remains held.

Four length flags and one question mismatch appeared, including the question mismatch on one D edge. No automated flag appeared in the held pair or three blinded consensus spots. The paired model outputs can share systematic mistakes. The degenerate interval for perfect agreement describes reuse of these observations. It implies no guarantee on unseen text. All earlier readers, grades and release exclusions remain unchanged.

Run `python -B -m knowgraph.calibration_audit_ui` to replay the [private review page](calibration-review.md). Independent byte checks verified all 38 machine aids, including a controlled retry, 10 distinct Vietnamese witnesses and 24 native sides. The page strips lane votes and control IDs. Offline Chromium displayed all 36 bilingual and 12 Vietnamese reading examples at 390 and 1,365 pixels. Bilingual decisions were disabled until an explicit language confirmation. Priority included the disagreement and one randomly ordered, deterministically selected agreement per language pair. No votes were entered. No network traffic, script errors or horizontal overflow appeared.
