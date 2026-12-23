# M6 • Local pilot judgments

Owner • Project maintainer · Last reviewed 2026-12-22 · [Index](index.md) · [Review policy](annotations.md) · [Evaluation](evaluation.md)

**Purpose.** Measure where two model families disagree before relying on their advice. The pilot contains 50 synthetic questions across nine slices with four candidates each. No model vote supplies a human label, approves a case, certifies a translation or changes retrieval. Both reviewers see the same evidence. Their independence is limited by shared prompts, source selection and possible training overlap.

## Reproduce the checks

Run from the project checkout. Keep the Mac’s oMLX settings unchanged. Confirm the server is idle and serving the exact model before each run. Finish one family before switching. The first request uses managed loading. A synthetic control must identify a direct answer and reject three unrelated excerpts.

```sh
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.pilot_judge qwen4 --workers 4
"$py" -B -m knowgraph.pilot_judge nemo --workers 4
```

The runner accepts only the [pilot](pilot-cases.md) digest beginning `c17d1721f1e1`. It verifies the private pointer, canonical version, original Markdown hash, exact Unicode slice, language, work, edition and chapter against the local study index. It refuses approved, historical and labeled cases. All requests use loopback with proxies and redirects disabled. No tools or generation overrides are sent.

One request per case includes the query, requested language and lettered excerpts. The model sees source metadata. It receives no case ID, candidate ID, prior answer, slice, rank or other reviewer vote. Each reviewer has a deterministic permutation derived independently from its alias, case and version. The two orders differ in 49 of 50 cases.

The rubric uses [the four relevance grades](evaluation.md) and independent booleans for exact wording, translation and requested source authority. False means unestablished. An unanswerable decision requires every grade below 2. An uncertain decision with null ratings becomes an abstention. Invalid, incomplete and abstained records yield no votes. Only a human can establish accuracy against a reference.

## Audit and resume

The [runner](../knowgraph/pilot_judge.py) requests strict `json_schema` and records enforcement, warnings, request digest, latency and token counts. A Warning header, tool response or unexpected model stops the run. Exact keys, grade types, batch token, evidence letters and stop status are checked. The [synthetic tests](../tests/test_pilot_judge.py) exercise these safeguards.

Results stay under `$KNOWGRAPH_HOME/pilot/judges/<version>/` in read-only `qwen4.json` and `nemo.json`. Staged cases remain in hidden per-model directories. Each file includes a canonical checksum. No raw prompt, excerpt, response or reasoning is persisted by the runner. Repeating a command validates an existing report or resumes checked cases after interruption. A lost response before checkpointing may require another request. Keep settings and worker count unchanged during recovery. Concurrent decoding and server sampling can vary across fresh runs.

## Local run

Grounded in oMLX 0.8.7 settings, model inventory, API schema and scheduler status on 2026-12-22. Four of eight available slots per family. Both use the same strict schema and rubric.

- Qwen4 uses `Qwen4-35B-A3B-oQ8e-BF16-PLE-BF16-MTP` with server thinking enabled. Cold control took 50.6 seconds. A warm control took 5.0 seconds.
- Nemo uses `NemoChonk-Nano-95B-A7B-Preview-oQ3h-mtp` with the server default for thinking.

The first cold Nemo control failed before any study case. The runner suppressed the raw response, so the precise cause is unknown. Five consecutive warm checks then passed unchanged. Both scored runs stayed on loopback and retained every invalid result without resampling.

| Model | Elapsed including warm control | Median concurrent case | Valid cases | Valid votes | Invalid cases |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen4 | 775.1 s | 46.1 s | 50 | 200 | 0 |
| Nemo | 266.7 s | 18.1 s | 46 | 184 | 4 |

Readback verified 100 staged case files against the two private reports, including all request digests. Both reports had mode 0400. Their file SHA-256 prefixes were `f85c97b36ef4` and `dfaed569ed6a` respectively. No Warning headers or explicit abstentions occurred. Four invalid cases leave 16 pairs unscored. Among the 184 comparable pairs, 91 grades matched exactly, 53 differed on the same side of the relevance threshold and 40 crossed it. Use the [blind calibration review](pilot.md) to assess the disagreements. Model agreement alone cannot determine correctness.
