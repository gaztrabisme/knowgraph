# M5 • Private Dream maintenance

Owner • Project maintainer · Last reviewed 2026-12-21 · [Index](index.md) · [Plan](plan.md) · [Decisions](decisions.md)

## Operation

Run `python -m knowgraph.dream` in the local project environment or choose consolidation in the study interface. The [implementation](../knowgraph/dream.py) uses a deterministic local process. No background schedule, model invocation or code change is triggered by startup. Keep all artifacts below `$KNOWGRAPH_HOME/personal` (default `~/Documents/Study/knowgraph-data/personal`). For an opt-in nightly trigger, `python -m knowgraph.dream --launch-agent` prints a launchd plist to standard output only. It records the active interpreter, checkout, data home and any explicit index location. Check these paths before considering installation. No scheduler is installed.

The template requests a run at 03:00 local time. The `--scheduled` guard accepts only 03:00–03:59 on AC power with at least 15 minutes of inactivity at launch. Missing, contradictory or unavailable status skips the run before opening reader data. These are initial defaults. The program does not wake the Mac or count sessions to trigger extra runs. Tests use simulated status and parse the plist without loading it.

1. Acquire the private writer lock. Read recorded reader events. Verify every cited passage ID against the current study collection, source hash, language, edition and offsets. Hold unanswered questions, absent sources or partial evidence out of publication. Preserve reader notes as literal, personal text. A verified link establishes a reference only. It does not validate the reader’s interpretation.
2. Generate `state/wiki/INDEX.md`, passage-keyed evolution logs under `state/wiki/concepts/` and a deterministic event ledger. Create an isolated worktree on a fresh dated branch in the private Git repository. Review staged paths and read back the staged text before fast-forwarding the clean private main branch. The engineering checkout stays separate.
3. Rebuild `study.duckdb` from the committed ledger in a private temporary directory and publish by atomic replacement. The database stores recorded and valid timestamps with reference hashes. Replaying an unchanged ledger reuses the cache. If interruption occurs after the Git merge, the next run rebuilds the cache. Changed or missing previously published evidence stops the run for review.
4. Consolidate the shared local question queue. Chat and inbox consume the same question ID. Acknowledging an existing question preserves the conversation evidence. No public corpus edge is certified by an answer.
5. Offer fixed, non-executable guidance through the approval queue. Different reflections on one passage can prompt a context check. Missing references can suggest asking for a source clue. A reusable recall hint requires explicit requests for earlier notes on the same passage across at least three distinct sessions. A conflicting preference suppresses it. These are possible review prompts. They do not establish doctrinal contradictions.

## Approval and recovery

Only a reader-approved proposal can write protected guidance. The allowed destinations are the private partner memory, retrieval prompt and recall skill Markdown. One approval affects one allowlisted path. Mixed paths, arbitrary proposal text and changes exceeding 149 lines or 8 KiB fail closed. Rejection leaves private Git state unchanged. A durable intent can recover an interrupted publication only after the ledger confirms the explicit approval. Interruption before that decision requires fresh approval. Approved prompts and skill notes remain passive guidance, with no executable payload. The partner reads the approved memory file.

A dirty private repository, changed configuration or inconsistent evidence needs local inspection before retry. Keep the existing files intact. Inspect `personal/dream-status.json` for counts from the last completed job. The [synthetic tests](../tests/test_dream.py) exercise replay, two answers to one question, rejection, interrupted database sync, the session threshold, protected file limits and changed evidence without reading private sessions.

As of 2026-12-21 no unattended reliability trial, gate-retry trend or behavioral improvement has been measured. The proposed four-week assessment remains open.
