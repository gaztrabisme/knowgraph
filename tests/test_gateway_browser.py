"""Browser → signed synthetic Access fixture → actual gateway → isolated study app.

The child browser driver may use a separate Python environment. A private pipe
carries request/response frames, never a network listener or an actual credential.
"""

import asyncio
import base64
import json
import os
from pathlib import Path
import sys


def test_signed_browser(tmp_path, monkeypatch):
    import pytest
    import httpx
    from knowgraph.partner import Partner
    from knowgraph.web import create_app
    import test_access_gateway as ac
    from test_product_backend import Source

    python = os.environ.get("KNOWGRAPH_BROWSER_PYTHON")
    if not python:
        pytest.skip("set KNOWGRAPH_BROWSER_PYTHON to exercise synthetic Access")
    monkeypatch.delenv("KNOWGRAPH_CONTEXT_HOME", raising=False)
    signer = ac.signing.__wrapped__()
    app = create_app(
        Partner(
            tmp_path.resolve(),
            retrieval=Source(),
            select=lambda *_: pytest.fail("Unexpected model use"),
        ),
        port=8788,
        gateway_secret=ac.SECRET,
    )
    gate = ac.app(
        ac.policy(tmp_path.resolve()),
        signer,
        httpx.ASGITransport(app=app, client=ac.LOOPBACK),
    )
    identities = dict(
        a=ac.token(signer), b=ac.token(signer, email=ac.SECOND, sub="demo-b")
    )

    async def run():
        proc = await asyncio.create_subprocess_exec(
            python,
            "-B",
            str(Path(__file__).resolve()),
            ac.ORIGIN,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=1024**2,
        )
        try:
            async with ac.client(gate) as client:
                while frame := await asyncio.wait_for(
                    proc.stdout.readline(), timeout=20
                ):
                    req = json.loads(frame)
                    if req.get("action") == "expire":
                        identities["a"] = ac.token(signer, exp=1)
                        result = {"ready": True}
                    elif req.get("action") == "role":
                        identities["a"] = ac.token(signer)
                        ac.policy(
                            tmp_path.resolve(), [dict(email=ac.FIRST, role="owner")]
                        )
                        result = {"ready": True}
                    elif req.get("action") == "revoke":
                        ac.policy(
                            tmp_path.resolve(), [dict(email=ac.FIRST, role="tester")]
                        )
                        result = {"ready": True}
                    else:
                        assert req["path"].startswith("/") and not req[
                            "path"
                        ].startswith("//")
                        client.cookies.clear()
                        headers = req["headers"]
                        assert not any(k.startswith("cf-") for k in headers)
                        headers[ac.ASSERTION] = identities[req["id"]]
                        response = await client.request(
                            req["method"],
                            ac.ORIGIN + req["path"],
                            headers=headers,
                            content=base64.b64decode(req["body"]),
                        )
                        result = dict(
                            status=response.status_code,
                            headers=dict(response.headers),
                            body=base64.b64encode(response.content).decode(),
                        )
                    proc.stdin.write(json.dumps(result).encode() + b"\n")
                    await proc.stdin.drain()
            assert await asyncio.wait_for(proc.wait(), timeout=10) == 0
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    asyncio.run(run())


def browser(origin):
    from playwright.sync_api import sync_playwright

    def exchange(data):
        print(json.dumps(data), flush=True)
        return json.loads(sys.stdin.readline())

    with sync_playwright() as pw:
        driver = pw.chromium.launch(
            executable_path=os.getenv("KNOWGRAPH_CHROMIUM"),
            headless=True,
            args=[
                "--disable-background-networking",
                "--disable-sync",
                "--no-first-run",
            ],
        )
        errors = []
        codes = []

        def start(uid):
            ctx = driver.new_context(
                viewport=dict(width=360, height=680), service_workers="block"
            )
            ctx.set_default_timeout(4000)

            def bridge(route):
                req = route.request
                if not req.url.startswith(origin + "/"):
                    errors.append("external request")
                    route.abort()
                    return
                path = req.url[len(origin) :]
                if path == "/cdn-cgi/access/logout":
                    route.fulfill(
                        status=200,
                        body="<main>signed out</main>",
                        content_type="text/html",
                    )
                    return
                response = exchange(
                    dict(
                        id=uid,
                        path=path,
                        method=req.method,
                        headers=req.all_headers(),
                        body=base64.b64encode(req.post_data_buffer or b"").decode(),
                    )
                )
                codes.append((path, response["status"]))
                route.fulfill(
                    status=response["status"],
                    headers=response["headers"],
                    body=base64.b64decode(response["body"]),
                )

            ctx.route("**/*", bridge)
            p = ctx.new_page()
            p.on("pageerror", lambda _: errors.append("script error"))
            p.goto(origin + "/")
            p.wait_for_selector("#accept,#send:enabled")
            if p.is_visible("#accept"):
                p.click("#accept")
            p.wait_for_selector("#send:enabled")
            p.click("#find")
            return p

        try:
            a, b = start("a"), start("b")
            for page, q in [(a, "Mưa mùa xuân"), (b, "New York")]:
                page.fill("#message", q)
                page.click("#send")
                page.wait_for_selector(".card")
                page.wait_for_selector("#send:enabled")
                assert (
                    page.locator(".recent").count() == 1
                    and page.locator(".recent").first.text_content() == q
                )
                assert "tester" in page.evaluate("state.role")
                assert (
                    page.evaluate(
                        "Object.keys(localStorage).length+Object.keys(sessionStorage).length"
                    )
                    == 0
                )
                assert not page.locator("footer button:has-text('Nhật ký')").count()
            a.click("#menu")
            a.click("#logout")
            a.wait_for_url("**/cdn-cgi/access/logout")
            assert not any(c["name"] == "__Host-study" for c in a.context.cookies())
            a = start("a")
            active = start("a")
            exchange(dict(action="expire"))
            a.click("#menu")
            a.click("#saved")
            a.wait_for_selector("#retry")
            assert not a.locator(".recent").count()
            exchange(dict(action="revoke"))
            b.click("#menu")
            b.click("#saved")
            b.wait_for_selector("#retry")
            assert not b.locator(".turn").count() and not b.locator(".recent").count()
            assert not errors and ("/api/logout", 200) in codes
            assert any(
                code in (401, 403) and path == "/api/bookmarks" for path, code in codes
            )
            exchange(dict(action="role"))
            active.click("#menu")
            active.click("#saved")
            active.wait_for_selector("#retry")
            assert not active.locator(".recent").count()
            assert codes[-1][0] == "/api/bookmarks" and codes[-1][1] in (401, 403, 503)
        except Exception:
            print(
                "synthetic gateway status codes",
                codes[-8:],
                "errors",
                errors,
                file=sys.stderr,
            )
            raise
        finally:
            driver.close()


if __name__ == "__main__":
    browser(sys.argv[1])
