# Blinded calibration of sentence overlaps

Owner • Project maintainer · 2026-12-22 · [Sentence alignment](sentence-alignment.md) · [Independent calibration audit](calibration-audit.md) · [Resume point](active-work.md)

## What this sample measures

The calibration compares independent model readings of the same **36 public sentence pairs and six synthetic controls**. It tests the distinction between complete correspondence, partial overlap and related subject matter. It is a small sample deliberately weighted toward difficult cases. Model agreement cannot establish translation quality, passage authority or population accuracy. These comparisons do not alter any sentence links or create approved judgments. They remain separate from the proposed 300-case study.

| Language pair | Ordinary | Split or merged | Newly accessible | Low cosine | Additional edition | Cross-publication | Controls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| English and Vietnamese | 4 | 2 | 2 | 2 | 1 | 1 | 2 |
| English and Simplified Chinese | 5 | 3 | 2 | 2 | 0 | 0 | 2 |
| Vietnamese and Simplified Chinese | 4 | 2 | 2 | 2 | 1 | 1 | 2 |

Each public pair is one exact directed edge from the reviewed [sentence snapshot](sentence-alignment.md), shown once in canonical language order. The 29 one-to-one edges and seven individual edges from larger groups span 38 distinct publication IDs. Three groups split one source across several targets, three join several sources to one target and one has multiple members on both sides. A single pair from a split can legitimately cover only part of its source. There are 37 coarse families after grouping related volumes of collected teachings and grouping the Hong Yin titles. The family count is a diversity check, not a proof of statistical independence.

## Sampling and exclusions

The [sampler](../knowgraph/calibration_sample.py) reconstructs each source using the release digest, edition, Unicode interval and local source bytes. It excludes previously suppressed links, passages in the historical diagnostic and 50-case pilot pools, earlier passage comparison samples, both sides of the earlier sentence screen, and overlaps with the pilot's checked Vietnamese counterparts and context. Matching normalized text from a barred unit is also excluded. Visible source clips must pass the release projection rule. The additional privacy screen limits excerpts to 12–280 characters, filters numeric, contact and markup patterns, and keeps the approved script. Only published source text and original synthetic controls enter the packet.

The deterministic selector prioritizes distinct publication IDs, avoids repeated normalized text and prefers different work families. It fills cross-publication and recovery cases first, then split shapes, newly accessible, low cosine and ordinary cases. Selection within each stratum uses a stable hash of the ordered unit IDs. Low cosine cases prioritize the smallest eligible cosine first, ranging from 0.720196 to 0.754718 here. Newly accessible means none of the visible source memberships had a linked request for that language in the earlier passage view. Tiny intersections that cannot independently return a translation do not count toward this check.

The three language combinations each include two synthetic controls. Two controls preserve full meaning, two omit a substantive clause, and two lack any matching proposition. One unrelated control uses the same topic with distinct facts. The control labels remain in the private mapping only.

## Frozen evidence

The private calibration directory uses mode 0700. The three original files are mode 0400. Opaque random IDs and a random permutation conceal work order, control positions and source identity. Only the blind array and the common rubric are judge inputs. No earlier score, file path, publication ID, query, chapter or source mapping appears in the array.

| Local file | Bytes | SHA-256 |
| --- | ---: | --- |
| `blind.json` | 12,237 | `cf45f6971503abe4cb7df3c9a778369c9d591dcdd61664a59a489a53885643e1` |
| `rubric.txt` | 1,086 | `6c78f2f18a7ef3ca3f895e7b63804b18ce991115ed72a152bd85018d1d69fbbf` |
| `private.json` | 34,343 | `a61138f27918ce066934651dba7c9b4bb22a9be0d0e0cf33d00270c51da6e1cf` |

The rubric uses **F** for full preservation in both directions, **P** for substantive partial correspondence, **D** for unrelated or merely topical content and **U** for insufficient evidence. Changed facts or meaningful omissions preclude F. Shared terminology alone cannot justify P. Layout differences alone have no effect.

## Private replay

From the project root run the following to replay source selection and validate the frozen mapping. Recreating random IDs would change the blind digest, so keep the original packet.

```sh
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.calibration_sample verify
```

The local grading command is `"$py" -B -m knowgraph.calibration_sample qwen`. It reuses validated complete request records and issues only missing batches to the local loopback server. It verifies the model identity, idle capacity and consistent settings before each group. It rejects redirects, warnings, tool calls, incomplete output, duplicate IDs, omitted or extra keys, unsupported codes and malformed usage. There is no provider fallback. The [synthetic tests](../tests/test_calibration_sample.py) exercise balanced selection, blinding, answer validation, stale evidence, immutable files and complete cache replay with network calls disabled.

## Local Qwen4 run

The local oMLX 0.8.7 server returned the exact model ID `Qwen4-35B-A3B-oQ8e-BF16-PLE-BF16-MTP`. The runner presented the frozen array in seven contiguous batches of six pairs with two concurrent requests, the same rubric on each call and a strict per-batch JSON schema. All 42 responses were valid. The six synthetic controls matched the expected categories. On the 36 public pairs, Qwen4 returned 23 full, 11 partial, two unrelated or merely topical, and zero uncertain. Neither the controls nor this single model's judgment certify the public pairs.

Server-reported use totaled 4,820 prompt tokens and 7,572 completion tokens. A second pass with the client disabled validated the complete cache and reproduced both output digests. The response map `qwen.json` has SHA-256 `7b1e22e7e0152c9e71c242a794225eecfbf230cf02fe709af4832c9a3cf9ec95`. The execution record `qwen-run.json` has SHA-256 `aba404a29b4546baea8cbb2ab5e5fbfac0f276958dcc499e19020b5cea145659`. It records the model, endpoint, settings fingerprint, ordered request and response digests, timing and usage. No result was reused as a human label.
