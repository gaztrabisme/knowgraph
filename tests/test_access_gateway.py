"""Signed synthetic Access identities and an entirely in-process backend."""

import asyncio
from hashlib import sha256
import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from knowgraph import access_gateway as gw
from knowgraph import access_launch, web

TEAM = "demo"
ISS = "https://demo.cloudflareaccess.com"
AUD = "a" * 64
HOST = "study.example.test"
ORIGIN = "https://" + HOST
SECRET = "x" * 64
ASSERTION = "Cf-Access-Jwt-Assertion"
FIRST = "a@example.test"
SECOND = "b@example.test"
LOOPBACK = ("127.0.0.1", 1234)


@pytest.fixture(scope="module")
def signing():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(signing, *, headers=None, **changes):
    now = int(time.time())
    claims = dict(
        iss=ISS,
        aud=[AUD],
        iat=now,
        nbf=now,
        exp=now + 1800,
        type="app",
        sub="demo-a",
        email=FIRST,
        identity_nonce="test",
        country="XX",
    )
    claims.update(changes)
    return jwt.encode(
        claims, signing, algorithm="RS256", headers={"kid": "test", **(headers or {})}
    )


def policy(tmp_path, readers=None):
    tmp_path.chmod(0o700)
    p = tmp_path / "policy.json"
    p.write_text(
        json.dumps(
            dict(
                enabled=True,
                team=TEAM,
                audience=AUD,
                host=HOST,
                readers=readers
                or [dict(email=e, role="tester") for e in (FIRST, SECOND)],
            )
        )
    )
    p.chmod(0o600)
    return p


def app(path, signing, upstream=None, jwks=None, owner=None):
    def keys(req):
        assert str(req.url) == ISS + "/cdn-cgi/access/certs"
        assert not set(req.headers) & {
            "cookie",
            "authorization",
            "cf-access-jwt-assertion",
            "x-study-gateway",
        }
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing.public_key()))
        jwk.update(kid="test", alg="RS256", use="sig")
        return httpx.Response(200, json={"keys": [jwk]})

    if upstream is None:
        root = path.parent / "data"
        root.mkdir(mode=0o700, exist_ok=True)
        backend = web.create_app(
            port=8788, gateway_secret=SECRET, gateway_owner=owner, home=root
        )
        upstream = httpx.ASGITransport(app=backend, client=LOOPBACK)
    return gw.create_app(
        path,
        gateway_secret=SECRET,
        jwks_transport=httpx.MockTransport(jwks or keys),
        upstream_transport=upstream,
    )


def client(gateway, assertion=None, *, host=ORIGIN, address=LOOPBACK):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=gateway, client=address),
        base_url=host,
        trust_env=False,
        headers={ASSERTION: assertion} if assertion else {},
    )


def post(c, path, csrf, body=None, **headers):
    return c.post(
        "/api/" + path,
        json=body or {},
        headers={"Origin": ORIGIN, "X-Study-Token": csrf, **headers},
    )


def test_two_workspace_consent_preferences_logout(tmp_path, signing):
    gateway = app(policy(tmp_path), signing)
    a = token(signing)
    b = token(signing, email=SECOND, sub="demo-b", email_verified=True)

    async def run():
        async with client(gateway, a) as one, client(gateway, b) as two:
            assert (await one.get("/")).status_code == 200
            state = await one.get(gw.STATE)
            assert state.status_code == 200, state.content
            assert state.json()["consent_required"]
            assert "no-store" in state.headers["cache-control"]
            cookie = state.headers["set-cookie"].lower()
            assert all(
                s in cookie
                for s in (
                    "__host-study=",
                    "secure",
                    "httponly",
                    "samesite=strict",
                    "path=/",
                )
            )
            assert "domain=" not in cookie
            ac = state.json()["token"]
            bc = (await two.get(gw.STATE)).json()["token"]
            assert ac != bc and ac == (await one.get(gw.STATE)).json()["token"]
            assert (
                await post(one, "preferences", ac, {"display_name": "alpha"})
            ).status_code >= 400
            for c, csrf, name in [(one, ac, "alpha"), (two, bc, "beta")]:
                assert (
                    await post(
                        c,
                        "consent",
                        csrf,
                        {"accept": True, "version": "full-review-v2"},
                    )
                ).status_code == 200
                assert (
                    await post(c, "preferences", csrf, {"display_name": name})
                ).status_code == 200
            for c, name in [(one, "alpha"), (two, "beta")]:
                state = (await c.get(gw.STATE)).json()
                assert state["preferences"]["display_name"] == name
                assert state["role"] == "tester" and state["mode"] == "gateway"
            sid = one.cookies.get(gw.COOKIE)
            assert (await post(two, "preferences", ac)).status_code == 403
            assert (await post(one, "logout", ac, {"x": 1})).status_code == 403
            assert (await post(one, "logout", ac)).status_code == 200
            assert not one.cookies.get(gw.COOKIE)
            assert (
                await post(one, "preferences", ac, Cookie=gw.COOKIE + "=" + sid)
            ).status_code == 401
            assert (await two.get(gw.STATE)).json()["token"] == bc

    asyncio.run(run())


def test_access_document_shape_and_denials(tmp_path, signing):
    gateway = app(policy(tmp_path), signing)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())

    async def run():
        async with client(gateway) as c:
            assert (await c.get(gw.IDENTITY)).status_code == 401
            for changes in (
                {"email_verified": False},
                {"email_verified": 1},
                {"email_verified": "true"},
                {"email": "guest@example.test"},
                {"aud": [AUD, "other"]},
                {"type": "org"},
                {"sub": ""},
                {"iss": ISS + "/other"},
                {"exp": now - 1},
                {"nbf": now + 900},
                {"iat": now + 900},
                {"exp": float(now + 100)},
                {"service_token_id": "service"},
                {"common_name": "machine"},
                {"headers": {"kid": "absent"}},
                {"headers": {"jku": "https://invalid.test"}},
            ):
                assert (
                    await c.get(
                        gw.IDENTITY, headers={ASSERTION: token(signing, **changes)}
                    )
                ).status_code in (401, 403)
            for bad in [
                token(other),
                "malformed",
                jwt.encode(
                    {"email": FIRST},
                    b"x" * 32,
                    algorithm="HS256",
                    headers={"kid": "test"},
                ),
            ]:
                assert (
                    await c.get(gw.IDENTITY, headers={ASSERTION: bad})
                ).status_code in (401, 403)
            valid = token(signing)
            r = await c.get(gw.IDENTITY, headers={ASSERTION: valid})
            assert r.json() == {
                "principal": sha256((ISS + "\ndemo-a").encode()).hexdigest(),
                "ready": True,
            }
            assert not r.cookies
            assert (
                await c.get(gw.STATE, headers=[(ASSERTION, valid)] * 2)
            ).status_code == 403

    asyncio.run(run())


def test_startup_owner_pin_no_trust_before_restart(tmp_path, signing):
    p = policy(tmp_path, [dict(email=FIRST, role="owner")])
    old = app(p, signing)
    valid = token(signing)

    async def run():
        async with client(old, valid) as c:
            identity = (await c.get(gw.IDENTITY)).json()
            assert not identity["ready"]
            assert (await c.get(gw.STATE)).status_code == 403
            pid = identity["principal"]
            policy(tmp_path, [dict(email=FIRST, role="owner", principal=pid)])
            assert (await c.get(gw.STATE)).status_code == 503
        async with client(app(p, signing, owner=pid), valid) as c:
            assert (await c.get(gw.STATE)).json()["role"] == "owner"
            assert (
                await c.get(
                    gw.IDENTITY, headers={ASSERTION: token(signing, sub="other")}
                )
            ).status_code == 403
            for path in web.OWNER_ONLY:
                assert (await c.post(path)).status_code == 404

    asyncio.run(run())


def test_path_headers_csrf_and_restart(tmp_path, signing):
    p = policy(tmp_path)
    gateway = app(p, signing)
    a = token(signing)
    b = token(signing, email=SECOND, sub="demo-b")

    async def run():
        async with client(gateway, a) as c:
            assert (await c.get("/api/bookmarks")).status_code == 401
            for h in (
                {"Host": "invalid.test"},
                {"Origin": "https://invalid.test"},
                {"Cf-Access-Client-Id": "x"},
                {"X-Study-Principal": "x"},
                {"X-Study-Gateway": SECRET},
                {"X-Study-Role": "owner"},
                {"X-Forwarded-Proto": "http"},
                {"Sec-Fetch-Site": "cross-site"},
            ):
                assert (await c.get(gw.STATE, headers=h)).status_code == 403
            for path in ("/api/state?a", "/api/%73tate", "/docs", "/api/state/"):
                assert (await c.get(path)).status_code >= 400
            csrf = (await c.get(gw.STATE)).json()["token"]
            sid = c.cookies.get(gw.COOKIE)
            assert (
                await post(c, "logout", csrf, Origin="https://invalid.test")
            ).status_code == 403
            assert (await post(c, "logout", "wrong")).status_code == 403
            assert (
                await c.post(gw.LOGOUT, json={}, headers={"X-Study-Token": csrf})
            ).status_code == 403
            assert (
                await c.post(gw.LOGOUT, json={}, headers={"Origin": ORIGIN})
            ).status_code == 403
            assert (
                await c.post(
                    gw.LOGOUT,
                    json={},
                    headers=[("Origin", ORIGIN)] + [("X-Study-Token", csrf)] * 2,
                )
            ).status_code == 403
            assert (
                await post(c, "preferences", csrf, {"x": "a" * 17000})
            ).status_code == 413
            async with client(app(p, signing), a) as reset:
                assert (
                    await post(reset, "preferences", csrf, Cookie=gw.COOKIE + "=" + sid)
                ).status_code == 401
            assert (
                await post(c, "preferences", csrf, **{ASSERTION: b})
            ).status_code == 401
            assert (await post(c, "preferences", csrf)).status_code == 401
            csrf = (await c.get(gw.STATE)).json()["token"]
            policy(tmp_path, [dict(email=FIRST, role="tester")])
            assert (await post(c, "preferences", csrf)).status_code == 401
            assert (await c.get(gw.IDENTITY, headers={ASSERTION: b})).status_code == 403
            p.unlink()
            assert (await c.get(gw.STATE)).status_code == 503

    asyncio.run(run())


def test_transport_and_proxy(tmp_path, signing):
    calls = []

    def origin(req):
        calls.append(req)
        return httpx.Response(
            200,
            json={"mode": "gateway", "role": "tester", "token": ""},
            headers={"set-cookie": "upstream=secret", "x-other": "ignored"},
        )

    p = policy(tmp_path)
    gwapp = app(p, signing, upstream=httpx.MockTransport(origin))
    valid = token(signing)

    async def run():
        async with client(gwapp, valid, host="http://" + HOST) as c:
            assert (await c.get(gw.STATE)).status_code == 403
            headers = {
                "CF-Visitor": '{"scheme":"https"}',
                "X-Forwarded-Proto": "https",
                "Authorization": "Bearer synthetic",
                "Cookie": "CF_Authorization=synthetic",
                "Cf-Access-Authenticated-User-Email": SECOND,
            }
            response = await c.get(gw.STATE, headers=headers)
            assert (
                response.status_code == 200
                and "upstream" not in response.headers["set-cookie"]
            )
            assert "x-other" not in response.headers
        async with client(gwapp, valid, address=("192.0.2.1", 1234)) as c:
            assert (await c.get(gw.STATE)).status_code == 403
        assert len(calls) == 1
        req = calls[0]
        assert str(req.url) == gw.UPSTREAM + gw.STATE
        assert (
            req.headers["x-study-gateway"] == SECRET
            and req.headers["x-study-role"] == "tester"
        )
        assert req.headers["x-study-principal"] == gw.principal(ISS, "demo-a")
        assert not any(
            k.startswith(("cf-", "authorization", "cookie", "x-forwarded"))
            for k in req.headers
        )

    asyncio.run(run())


def test_fail_closed_keys(tmp_path, signing):
    calls = []

    def redirect(req):
        calls.append(req)
        return httpx.Response(302, headers={"location": "https://invalid.test"})

    gateway = app(policy(tmp_path), signing, jwks=redirect)

    async def run():
        async with client(gateway, token(signing)) as c:
            for _ in range(2):
                assert (await c.get(gw.STATE)).status_code == 503
            assert len(calls) == 1
        async with client(gw.create_app()) as c:
            assert (await c.get(gw.STATE)).status_code == 503

    asyncio.run(run())


def test_per_principal_limit_and_expiry(tmp_path, signing, monkeypatch):
    gateway = app(policy(tmp_path), signing)
    monkeypatch.setattr(gw, "LIMIT", 2)
    monkeypatch.setattr(gw, "TTL", 0.01)

    async def run():
        async with client(gateway, token(signing)) as c:
            await c.get(gw.STATE)
            await asyncio.sleep(0.02)
            assert (await c.get("/api/bookmarks")).status_code == 401
            assert (await c.get(gw.STATE)).status_code == 429
            assert (
                await c.get(
                    gw.IDENTITY,
                    headers={ASSERTION: token(signing, email=SECOND, sub="demo-b")},
                )
            ).status_code == 200

    asyncio.run(run())


def test_private_policy_and_explicit_activation(tmp_path, monkeypatch):
    p = policy(tmp_path)
    p.chmod(0o644)
    with pytest.raises(gw.Denied):
        gw.load_policy(p)
    p.chmod(0o600)
    p.write_text(p.read_text().replace('"enabled": true', '"enabled": false'))
    with pytest.raises(gw.Denied):
        gw.load_policy(p)
    monkeypatch.setattr("sys.argv", ["knowgraph-access", "--config", str(p)])
    with pytest.raises(SystemExit):
        access_launch.main()
    assert gw.GET == set("/" + x for x in web.ASSETS) | {
        "/",
        gw.STATE,
        "/api/bookmarks",
        "/api/reflections",
    }
    assert not web.OWNER_ONLY & gw.POST


def test_policy_revocation_during_request_and_size_limit(
    tmp_path, signing, monkeypatch
):
    p = policy(tmp_path)

    async def run():
        def late(req):
            p.unlink()
            return httpx.Response(
                200,
                json={
                    "token": "",
                    "mode": "gateway",
                    "role": "tester",
                    "sample": "not_returned",
                },
            )

        async with client(
            app(p, signing, httpx.MockTransport(late)), token(signing)
        ) as c:
            r = await c.get(gw.STATE)
            assert (
                r.status_code == 503 and "not_returned" not in r.text and not r.cookies
            )
        monkeypatch.setattr(gw, "MAX_REPLY", 10)
        async with client(app(policy(tmp_path), signing), token(signing)) as c:
            assert (await c.get(gw.STATE)).status_code == 502

    asyncio.run(run())


def test_owner_dashboard_consent_withdrawal_and_clear(tmp_path, signing):
    from knowgraph.reader_review import review

    root = tmp_path / "data"
    gateway = app(policy(tmp_path), signing)
    pid = gw.principal(ISS, "demo-a")
    a, b = token(signing), token(signing, email=SECOND, sub="demo-b")
    assert not review(root, web.PRINCIPAL)["readers"]

    async def run():
        async with (
            client(gateway, a) as one,
            client(gateway, a) as other,
            client(gateway, b) as two,
        ):
            ac = (await one.get(gw.STATE)).json()["token"]
            assert not review(root, web.PRINCIPAL)["readers"]
            bc = (await two.get(gw.STATE)).json()["token"]
            for c, csrf in [(one, ac), (two, bc)]:
                assert (
                    await post(
                        c,
                        "consent",
                        csrf,
                        {"accept": True, "version": "full-review-v2"},
                    )
                ).status_code == 200
            assert (await other.get(gw.STATE)).status_code == 200
            note = (
                await post(one, "reflection", ac, {"text": "A test reflection."})
            ).json()
            assert (await two.get("/api/reflections")).json()["reflections"] == []
            assert (
                await post(two, "reflection/delete", bc, {"id": note["id"]})
            ).status_code == 422
            assert (
                review(root, web.PRINCIPAL, pid)["reflections"][0]["id"] == note["id"]
            )
            assert (await post(one, "consent", ac, {"accept": False})).json() == {
                "consent": False
            }
            assert (await other.get("/api/reflections")).status_code == 401
            with pytest.raises(ValueError):
                review(root, web.PRINCIPAL, pid)
            ac = (await one.get(gw.STATE)).json()["token"]
            assert (
                await post(one, "account/delete", ac, {"confirm": True})
            ).status_code == 200
            assert len(review(root, web.PRINCIPAL)["readers"]) == 1
            assert (await two.get(gw.STATE)).json()["token"] == bc
            ac = (await one.get(gw.STATE)).json()["token"]
            assert (
                await post(
                    one, "consent", ac, {"accept": True, "version": "full-review-v2"}
                )
            ).status_code == 200
            assert (await one.get("/api/reflections")).json() == {"reflections": []}

    asyncio.run(run())


def test_launch_helper_binds_only_loopback_and_keeps_secret_private(
    tmp_path, monkeypatch
):
    policy_file = policy(tmp_path)
    bound = []
    spawned = []

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def bind(self, address):
            bound.append(address)

    class Process:
        def __init__(self, *, target, args, daemon):
            assert target is access_launch.upstream and daemon
            spawned.append(args)

        def start(self):
            pass

        def join(self):
            pass

        def is_alive(self):
            return False

    class Server:
        def run(self, *, sockets):
            assert len(sockets) == 1 and sockets[0] is not spawned[0][0]

    from types import SimpleNamespace

    monkeypatch.setattr(access_launch, "socket", SimpleNamespace(socket=Socket))
    monkeypatch.setattr(
        access_launch,
        "multiprocessing",
        SimpleNamespace(
            get_context=lambda mode: SimpleNamespace(Process=Process)
            if mode == "spawn"
            else None
        ),
    )
    monkeypatch.setattr(
        access_launch, "server", lambda app, port: Server() if port == 8790 else None
    )
    for _ in range(2):
        access_launch.run(policy_file)
    assert bound == [("127.0.0.1", 8788), ("127.0.0.1", 8790)] * 2
    assert len(spawned) == 2 and spawned[0][1] != spawned[1][1]
    for _, key, owner in spawned:
        assert owner is None and len(key) == 64 and key not in policy_file.read_text()


def test_explicit_routes_agree_with_web(tmp_path):
    app = web.create_app(port=8788, gateway_secret=SECRET, home=tmp_path)
    expected = {route.path for route in app.routes if "POST" in route.methods}
    assert gw.POST == expected - web.OWNER_ONLY
    assert gw.POST.isdisjoint(web.OWNER_ONLY)
    assert gw.IDENTITY not in gw.GET and gw.LOGOUT not in gw.POST
