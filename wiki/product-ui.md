# Study Partner browser guide

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Conversation service](product-backend.md) · [Invite access](access.md) · [Retrieval results](context-eval.md)

## Start a reading session

On this Mac, run `./study web` from the project root and open [Study Partner](http://127.0.0.1:8787). This starts the local owner interface only. Treat the local OS account and other processes on this Mac as trusted. The separate invitation path is disabled by default. A browser on another device cannot reach this address on the Mac.

**Trò chuyện** asks a reflective question based on checked phrases. **Tra cứu** retrieves passages and skips conversational inference. Both save a turn. Enter sends on a hardware keyboard and Shift+Enter adds a line. Use the arrow on a phone. Choose VI or EN in the header. Select a work in the composer and open **Tuỳ chọn** to choose original, structure or contextual search when available. Original remains the default after the [paired diagnostic](context-eval.md). To revisit the same choices next time, save the current defaults in **Cài đặt**.

Use the top-left menu on a phone. Search history by words in a question, answer or returned source. Open any conversation to continue. The pen icon or **Cuộc trò chuyện mới** clears the composer and starts a fresh conversation. Deleting a conversation removes its linked feedback and bookmarks. Keep separate saved reflections under review.

## Inspect the source

For a chat turn the browser first displays verified passages. The next request asks for a checked reflective question, without streaming model output. A failed connection can leave the saved turn waiting. Choose **Tiếp tục suy ngẫm** to finish it after checking history. Source identity and exact text must still match. Where available, open the larger question and answer or verse section. The question appears in yellow and the answer has a green underline only when both boundaries are known.

Read the highlighted wording within its source card. **Vị trí nguồn** shows the edition, source identity, half-open character interval and SHA-256. **Ngữ cảnh & đối chiếu** rechecks the original and shows adjacent passages where available. English and Simplified Chinese comparisons are optional. Select them before sending a turn. Language candidates can cover only part of an excerpt or come from a different publication. Treat them as reading suggestions. A card that fails source verification must be looked up again.

Use the bookmark icon to keep a passage and **Đã đánh dấu** to return. **Phản hồi** records a specific issue on an individual passage or the response. **Sửa ý** ties the next message to that earlier turn or passage. Clarify the intended wording instead of assuming the earlier interpretation was retained. If the local model is busy, times out or returns an unverified suggestion, the interface keeps checked evidence available. A connection error can occur after a turn was saved. Check history before resending.

## Reader control

**Suy ngẫm của tôi** saves a note only on an explicit action. Related notes can reappear in that reader’s future conversations, separately from cited passages. Delete one to stop future recall. A different reader does not receive the note or its interpretation. On the local Mac, **Sổ tay** still exposes questions, approval diffs, recorded history and manual consolidation. Personal notebook approvals and system-level controls remain unavailable in the invited interface.

For invited testers, the first-use Vietnamese and English notice explains Google sign-in, Cloudflare HTTPS termination and possible processing in transit, local inference and storage, and administrator access to the Mac. With current `full-review-v2` consent the project owner can review all test data locally for product improvement. This includes profile, settings, bookmarks, chats, answers, source cards, feedback, saved reflections and diagnostics. Written history persists until deletion. Detailed traces are subject to the 30-day retention policy. Declining blocks use. Withdrawing in **Cài đặt** blocks continued access and future dashboard review. Withdrawal does not erase stored data. Choose **Xóa dữ liệu của tôi** for that purpose.

On the local owner page, open **Cài đặt → Góp ý thử nghiệm** to inspect feedback counts and individual consenting reader records. Reviewing a regression proposal records a decision on one case. No feedback action automatically changes shared retrieval, teaches the model or rates a person’s beliefs. The owner can also inspect, replay and delete local traces. Replay creates a fresh turn. Trace expiry or a changed source can prevent replay.

## Installation and privacy

Use the browser’s installation action or Add to Home Screen where supported. The manifest includes local icons. The service worker never intercepts requests, caches pages or stores private responses. The app requires an active connection to the serving Mac. It makes same-origin requests with browser caching disabled and stores no conversation content in browser storage. Sign out before sharing a device. Authentication failures clear the current view. An invited session rechecks its identity when the tab returns to the foreground. Do not assume a browser can erase the operating system’s task-switcher snapshots, downloads or user-managed backups.

## Recheck

The [loopback browser tests](../tests/test_product_ui.py) use disposable workspaces and synthetic excerpts. The [signed gateway browser test](../tests/test_gateway_browser.py) uses two synthetic Access identities, an in-process signing fixture, a mocked key response and the real application behind its gateway. A private process pipe connects browser requests to the gateway. It neither contacts an identity service nor exposes a public listener. Set `KNOWGRAPH_BROWSER_PYTHON` to an installed Python interpreter with Playwright and `KNOWGRAPH_CHROMIUM` to a matching local Chromium executable. Optional `KNOWGRAPH_UI_SHOTS` saves synthetic screenshots to an existing private directory.

```sh
PYTHONPATH=.venv/site-packages ../knowledge-base/.venv/bin/python -B -m pytest -q \
  tests/test_product_ui.py tests/test_gateway_browser.py
```

These tests exercise small and large browser viewports, saved choices, keyboard consent, session failure, local review and reader isolation. An additional isolated check opened the real source collection through all three search profiles. It verified displayed text, context, comparison suggestions, trace replay and deletion without saving a turn in the owner's journal. Browser emulation cannot establish installation or reachability on a real phone.
