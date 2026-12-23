# Conversation service and reader privacy

Owner • Project maintainer · Reviewed 2026-12-22

See the [resume point](active-work.md), [earlier partner](partner.md), [Dream](dream.md), [service](../knowgraph/web.py) and [regression checks](../tests/test_product_backend.py).

## Reading and recall

The default Mac service stays on loopback. Its SQLite ledger in `$KNOWGRAPH_HOME/personal/memory.sqlite` adds separate chat tables beside earlier notebook events. Opening the notebook still shows those earlier records. Web chats never enter the Git notebook automatically. Each saved search or conversation retains its question, identifiers, reply target, verified cards, source hashes, editions, offsets and reader feedback. The title comes from the initial message. Search uses case and accent folding, so results may include close spellings.

The original passage boundaries remain the default. The contextual baseline mirrors original IDs using a read-only matrix and keyword index to avoid competing for the embedded Qdrant lock. Without the contextual release, legacy retrieval remains available. The structure and hybrid alternatives require the pinned release. Ranks can differ between retrieval implementations. Every card must pass exact readback, language, edition, scope, script and content-anchor checks. The reader sees up to four distinct, nonoverlapping matches. Optional adjacent passages stay inside their chapter. Grouped context preserves the exact larger source when a question or verse spans chunks. English and Simplified Chinese comparisons use only released direct sentence links and remain provisional.

A follow-up or correction creates a new turn. A selected target takes precedence over the latest turn. Explicit corrections replace the search wording. Bare objections ask for another clue. A request for more skips previous hits. These rules are heuristic. They never change the original record. Bookmarks, feedback and explicitly saved reflections are separate. Up to three saved reflections sharing query terms can resurface for that reader alone. Deleting a reflection stops future recall. No review or interpretation becomes citation evidence.

The browser asks for a deferred turn, renders verified evidence and then requests a bounded local reflection. The isolated Goose ACP process has no tools. Qwen4 selects a numbered phrase and a question type. The service checks the phrase verbatim on its card before rendering one bounded question in Vietnamese or English. Two previous turns at most can enter the prompt within one branch, language, profile and work scope. Prior turns and personal notes are separate from sources. Search mode skips generation. Failing verification, contention, abstention or the 22-second shared generation budget leaves checked passages visible. No unverified prose streams to the reader.

## Loopback gateway contract

Start the dedicated upstream only through the configured gateway launcher. The module entry point is `python -m knowgraph.web --gateway --port 8788` with `PYTHONPATH=.venv/site-packages` plus the knowledge-base interpreter. It requires a process-only `KNOWGRAPH_GATEWAY_SECRET` of 32–256 printable non-space ASCII characters. Never paste keys into commands or logs. No separate upstream runs by default.

The proxy verifies identity, invitation and role on every request and constructs new headers. Host must be `127.0.0.1:8788`. Send exactly one each of `X-Study-Gateway`, `X-Study-Principal` and `X-Study-Role`. The principal is the lowercase SHA-256 of UTF-8 issuer, newline and subject. Do not forward browser identity headers or cookies. Gateway state has an empty token for replacement with the proxy's session CSRF token. Validate `X-Study-Token` and same-origin on every browser POST. Logout and identity checks terminate at the proxy. No listener in this service accepts public connections.

| Gateway pass-through | Paths |
|---|---|
| GET assets | `/`, `/index.html`, `/app.js`, `/styles.css`, `/worker.js`, `/manifest.webmanifest`, `/icon-192.png`, `/icon-512.png`, `/apple-touch-icon.png` |
| GET under `/api/` | `state`, `bookmarks`, `reflections` |
| POST JSON under `/api/` | `turn`, `continue`, `search`, `conversations`, `conversation`, `conversation/delete`, `context`, `bookmark`, `feedback`, `consent`, `preferences`, `reflection`, `reflection/delete`, `account/delete` |

Each remote role and principal has a separate directory under `$KNOWGRAPH_HOME/readers/`. The optional `KNOWGRAPH_GATEWAY_OWNER` must match the verified owner principal to share the Mac web workspace. Even then the gateway omits admin, trace, replay, consolidation, approvals and notebook data. Account deletion cannot clear a shared Mac workspace. An isolated account can clear its web records while its invite is managed separately.

## Consent and review

Testers must accept `full-review-v2` explicitly. Earlier consent does not count. This authorizes the Mac owner to inspect all their test interactions, including saved reflections, preferences, chats, citations, bookmarks, corrections and diagnostics. No other reader sees those data. Withdrawal blocks further study and future dashboard access. It cannot undo previous views or remove the machine administrator's filesystem access. Deleting an account removes the live application records. Shared sources and existing backups are outside that operation.

Only the local owner can inspect the currently consenting roster and review a tester, with local origin and CSRF checks on every admin request. Recurrence counts group feedback across distinct consenting readers. Each on-demand replay checks up to four previously unreviewed cases per reader and summarizes failures in at most 50 traces. Dream runs the corresponding local-owner review separately. The comparison uses recorded original and corrected citation IDs against a fresh local retrieval. The reader's view remains a report, never a truth label. Approval records a private review decision only. No automatic edits affect corpus, policy, model settings or shared memory.

Detailed traces retain IDs, ranked candidates and rejection reasons, release and model settings identifiers, citations, error codes, retries and timings. They exclude raw prompts, message text, reflections, access headers and provider responses. Trace expiration runs on ledger access after 30 days. The local owner can inspect, replay into a new turn, delete one trace or purge all traces. Conversation deletion removes its turns, associated marks, corrections, attached reflections and replay records. Standalone reflections and other chats remain until deleted.

## Verification on 2026-12-22

The local oMLX 0.8.7 probe and server settings showed Qwen4 35B MTP loaded with thinking enabled. The live Goose relay sent named strict JSON schemas, observed no HTTP warning and checked response identity, end-of-stream status, required fields and selected text. No model settings changed.

| Synthetic browser interaction | Card visible | First model delta | First JSON content | Checked result |
|---|---:|---:|---:|---:|
| English question | 114 ms | 404 ms | 13.64 s | 14.01 s |
| English correction in same conversation | 91 ms | 108 ms | 1.77 s | 3.31 s |
| Vietnamese question in new conversation | 94 ms | 106 ms | 5.33 s | 5.72 s |

The measured Chromium run used in-memory synthetic passages with the real local model. Card timing measured submission through two rendering frames after the quote appeared. The model timings begin at the local inference request. Checked result time includes server processing, excluding the gap between the two browser requests. Each turn returned one checked phrase without retries. Earlier trials included clarification, an invalid phrase, an English response exceeding 100 seconds before adding a budget, and a later safe timeout around 22 seconds. These small samples cannot establish typical latency or the real-use target.

Separately, the real offline indexes returned four distinct cards per query on two language probes. Eight default cards had 14 neighbors and 35 provisional sentence comparisons in total. Eight structure or hybrid cards had exact parent intervals and 32 comparisons. These are integration checks, not judged relevance scores. The 300-case evaluation remains separate.
