"""Check synthetic conversations in a loopback Chromium, with no outside service."""

import json
import os
from pathlib import Path
import subprocess
import socket
import threading
from contextlib import contextmanager
import time


def test_no_browser_data_sink_and_installable_icons():
    root = Path(__file__).parents[1] / "knowgraph/static"
    js = (root / "app.js").read_text()
    worker = (root / "worker.js").read_text()
    for bad in (
        "innerHTML",
        "document.write",
        "localStorage",
        "sessionStorage",
        "indexedDB",
        "caches.",
        "eval(",
        "sendBeacon(",
    ):
        assert bad not in js + worker
    assert "fetch(" not in worker and "respondWith" not in worker
    assert 'cache: "no-store"' in js and 'redirect: "manual"' in js
    assert "full-review-v2" in js and "X-Study-Token" in js
    manifest = json.loads((root / "manifest.webmanifest").read_text())
    assert manifest["start_url"] == "/" and manifest["scope"] == "/"
    for entry in manifest["icons"] + [
        dict(src="/apple-touch-icon.png", sizes="180x180")
    ]:
        data = (root / entry["src"][1:]).read_bytes()
        assert data.startswith(b"\x89PNG")
        assert (
            "x".join(str(int.from_bytes(data[i : i + 4], "big")) for i in (16, 20))
            == entry["sizes"]
        )


@contextmanager
def host(partner, remote):
    import uvicorn
    from knowgraph.web import create_app
    from test_product_backend import SECRET

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    app = create_app(partner, port=port, gateway_secret=SECRET if remote else None)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            log_level="error",
            host="127.0.0.1",
            port=port,
            proxy_headers=False,
            access_log=False,
            ws="none",
        )
    )
    thread = threading.Thread(
        target=server.run, kwargs=dict(sockets=[sock]), daemon=True
    )
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.03)
        assert server.started
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


def test_offline_study_browser(tmp_path, monkeypatch):
    import pytest
    from knowgraph.partner import Partner
    from test_product_backend import Source

    python = os.environ.get("KNOWGRAPH_BROWSER_PYTHON")
    if not python:
        pytest.skip("set KNOWGRAPH_BROWSER_PYTHON for local Chromium integration")
    monkeypatch.delenv("KNOWGRAPH_CONTEXT_HOME", raising=False)
    reader = Partner(
        tmp_path.resolve(),
        retrieval=Source(),
        select=lambda _, payload: dict(
            card=1,
            focus="word",
            first=json.loads(payload)["passages"][0]["text"].split()[0],
            second="",
        ),
    )
    with host(reader, False) as owner, host(reader, True) as gateway:
        subprocess.run(
            [python, "-B", str(Path(__file__).resolve()), owner, gateway],
            check=True,
            timeout=100,
        )


def verify_browser(local, remote):
    from playwright.sync_api import sync_playwright

    allowed = (local + "/", remote + "/")
    errors = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(
            executable_path=os.environ.get("KNOWGRAPH_CHROMIUM"),
            headless=True,
            args=[
                "--disable-background-networking",
                "--disable-default-apps",
                "--disable-sync",
                "--no-first-run",
            ],
        )

        def instance(width, pid=None):
            ctx = browser.new_context(
                viewport={"width": width, "height": 800 if width <= 400 else 920}
            )
            ctx.set_default_timeout(4000)

            def dispatch(route):
                request = route.request
                if not request.url.startswith(allowed):
                    errors.append("external")
                    route.abort()
                    return
                if pid is None:
                    route.continue_()
                    return
                # Test double supplies a synthetic, per-reader authenticated gateway session.
                path = request.url.removeprefix(remote)
                if path == "/cdn-cgi/access/logout":
                    route.fulfill(
                        status=200, content_type="text/html", body="signed out"
                    )
                    return
                if path == "/api/logout":
                    route.fulfill(status=200, json={"ok": True})
                    return
                if (
                    request.method == "POST"
                    and request.headers.get("x-study-token") != pid
                ):
                    errors.append("wrong session")
                    route.abort()
                    return
                headers = {
                    **request.headers,
                    "x-study-gateway": "s" * 52,
                    "x-study-principal": pid * 64,
                    "x-study-role": "tester",
                }
                if path == "/api/state":
                    response = route.fetch(headers=headers)
                    route.fulfill(
                        response=response, json={**response.json(), "token": pid}
                    )
                else:
                    route.continue_(headers=headers)

            ctx.route("**/*", dispatch)
            page = ctx.new_page()
            page.on("pageerror", lambda _: errors.append("script"))
            page.on(
                "request",
                lambda r: errors.append("external")
                if not r.url.startswith(allowed)
                else None,
            )
            page.goto(remote if pid else local)
            return page

        def photo(page, name):
            directory = os.environ.get("KNOWGRAPH_UI_SHOTS")
            if directory:
                page.screenshot(
                    path=str(Path(directory) / ("product-" + name + ".png"))
                )

        def fits(page):
            assert page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth && [...document.querySelectorAll('#thread, .card, #panel, .composer')].every(n=>!n.clientWidth||n.scrollWidth<=n.clientWidth+1)"
            )

        def open_nav(page, button):
            if page.is_visible("#menu"):
                page.click("#menu")
            page.click(button)

        def send(page, text):
            count = page.locator(".turn").count()
            page.fill("#message", text)
            page.click("#send")
            page.locator(".turn").nth(count).wait_for()
            page.wait_for_selector("#send:enabled")

        owner = instance(1320)
        owner.wait_for_selector("#send:enabled")
        assert owner.evaluate("""()=>{
          const text="☔ Rain? Yes.";
          const s={text,group_kind:"qa",lang:"en",start_offset:20,question_start:22,question_end:27,answer_start:28,answer_end:32};
          const [,quote]=exchange(s);
          return quote.textContent===text&&quote.querySelector("mark").textContent==="Rain?"&&quote.querySelector(".answerText").textContent==="Yes."&&exchange({...s,answer_end:102}).length===1;
        }""")
        photo(owner, "desktop")
        fits(owner)
        owner.select_option("#lang", "en")
        owner.click("#find")
        send(owner, "Spring rain")
        assert owner.locator(".card").count() > 1
        owner.click(".card .titleRow button")
        owner.wait_for_selector('.card button[aria-pressed="true"]')
        owner.click(".card .actions>button")
        owner.wait_for_selector("#sheet #panel > blockquote")
        fits(owner)
        owner.click("#dismiss")
        owner.click("#saved")
        owner.wait_for_selector("#sheet .card")
        owner.click("#dismiss")
        owner.click(".card .feedback summary")
        owner.click(".card .feedback button:first-child")
        owner.wait_for_selector('.feedback button[aria-pressed="true"]')
        owner.click("footer button:nth-child(2)")
        send(owner, "New York")
        owner.click("footer>button:last-child")
        owner.wait_for_selector("#sheet pre")
        owner.click("#dismiss")
        owner.click("#restart")
        owner.click(".recent")
        owner.wait_for_selector(".turn")
        fits(owner)
        owner.click("#library")
        owner.wait_for_selector("#sheet")
        owner.click("#dismiss")
        owner.click("#reflections")
        owner.fill("#panel textarea", "Spring rain by the lake")
        owner.click("#panel .primary")
        owner.wait_for_selector(".reflection")
        owner.click("#dismiss")
        send(owner, "Spring rain")
        owner.wait_for_selector(".turn:last-of-type details")
        assert owner.evaluate("turns.at(-1).reflections.length===1")
        owner.click("#reflections")
        owner.once("dialog", lambda d: d.accept())
        owner.click("#panel .danger")
        owner.wait_for_selector(".reflection", state="detached")
        owner.click("#dismiss")
        for width in [320, 360, 390]:
            p = instance(width)
            p.wait_for_selector("#send:enabled")
            fits(p)
            if width == 360:
                photo(p, "mobile")
            p.click("#options")
            p.wait_for_selector("#sheet")
            fits(p)
            p.click("#dismiss")
            if width == 320:
                p.route("**/api/continue", lambda r: r.abort(), times=1)
            send(p, "Mưa mùa xuân")
            if width == 320:
                assert p.evaluate(
                    "turns.at(-1).status==='pending'&&turns.at(-1).cards.length>0"
                )
                p.get_by_role("button", name="Tiếp tục suy ngẫm").click()
                p.wait_for_selector("#send:enabled")
            assert p.evaluate("turns.at(-1).status!=='pending'")
            fits(p)
            if width == 360:
                photo(p, "mobile-reading")
            open_nav(p, "#restart")
            p.wait_for_selector("#welcome")
            p.context.close()
        c = instance(320, "d")
        c.set_viewport_size({"width": 320, "height": 480})
        c.wait_for_selector("#accept")
        fits(c)
        assert "Cloudflare" in c.locator("#panel").text_content()
        c.locator("#panel button").first.click()
        assert "Google" in c.locator("#panel").text_content()
        c.locator("#panel button").first.focus()
        for key in ("accept", "decline"):
            c.keyboard.press("Tab")
            assert c.evaluate("document.activeElement.id") == key
            c.locator("#" + key).scroll_into_view_if_needed()
            assert c.evaluate(
                "document.activeElement.getBoundingClientRect().bottom<=window.innerHeight"
            )
        c.keyboard.press("Enter")
        c.wait_for_selector("#retry")
        c.reload()
        c.wait_for_selector("#accept")
        c.click("#accept")
        c.wait_for_selector("#send:enabled")
        open_nav(c, "#logout")
        c.wait_for_url("**/cdn-cgi/access/logout")
        c.context.close()
        a, b = instance(360, "a"), instance(390, "b")
        for who in [a, b]:
            who.wait_for_selector("#accept")
            fits(who)
            assert who.is_hidden("#frame")
            if who == a:
                photo(who, "consent")
            who.click("#accept")
            who.wait_for_selector("#send:enabled")
            assert who.is_hidden("#library")
        open_nav(a, "#settings")
        a.fill("#panel input", "Reader A")
        a.click("#panel .primary")
        a.wait_for_selector("#sheetNotice:not(:empty)")
        a.click("#dismiss")
        a.reload()
        a.wait_for_selector("#send:enabled")
        open_nav(a, "#settings")
        assert a.locator("#panel input").input_value() == "Reader A"
        a.click("#dismiss")
        send(a, "Mưa mùa xuân")
        open_nav(a, "#reflections")
        a.fill("#panel textarea", "A private test reflection")
        a.click("#panel .primary")
        a.wait_for_selector("#panel .reflection")
        a.click("#dismiss")
        b.reload()
        b.wait_for_selector("#send:enabled")
        open_nav(b, "#reflections")
        b.wait_for_selector("#panel textarea")
        assert not b.locator(".reflection").count() and not b.locator(".recent").count()
        b.click("#dismiss")
        send(b, "New York")
        assert not b.evaluate("turns.at(-1).reflections.length")
        assert not a.locator('footer button:has-text("Nhật ký")').count()
        owner.click("#settings")
        owner.get_by_role("button", name="Tester review").click()
        owner.wait_for_selector("#panel .box")
        assert owner.locator("#panel .box").count() == 3
        owner.click("#panel .box button")
        owner.wait_for_selector("#panel details")
        owner.get_by_role("button", name="Replay feedback").click()
        owner.wait_for_selector("#sheetNotice:not(:empty)")
        owner.click("#dismiss")
        open_nav(a, "#settings")
        a.once("dialog", lambda d: d.accept())
        a.get_by_role("button", name="Rút lại đồng ý").click()
        a.wait_for_selector("#retry")
        assert not a.locator(".turn").count() and not a.locator("#panel *").count()
        owner.click("#settings")
        owner.get_by_role("button", name="Tester review").click()
        owner.wait_for_selector("#panel .box")
        assert owner.locator("#panel .box").count() == 2
        b.route(
            "**/api/bookmarks",
            lambda r: r.fulfill(status=401, json={"error": "expired"}),
        )
        open_nav(b, "#saved")
        b.wait_for_selector("#retry")
        assert not b.locator(".turn").count() and not b.locator(".recent").count()
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    import sys

    verify_browser(*sys.argv[1:])
