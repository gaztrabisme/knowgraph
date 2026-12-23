"""Opt-in Access origin. No domain, principal, token or fallback is built in."""

from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import asyncio
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import time

import httpx
import jwt
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

UPSTREAM = "http://127.0.0.1:8788"
COOKIE = "__Host-study"
GET = frozenset(
    (
        "/",
        "/index.html",
        "/app.js",
        "/styles.css",
        "/worker.js",
        "/manifest.webmanifest",
        "/icon-192.png",
        "/icon-512.png",
        "/apple-touch-icon.png",
        "/api/state",
        "/api/bookmarks",
        "/api/reflections",
    )
)
POST = frozenset(
    "/api/" + s
    for s in (
        "turn",
        "continue",
        "search",
        "conversations",
        "conversation",
        "conversation/delete",
        "context",
        "bookmark",
        "feedback",
        "consent",
        "preferences",
        "reflection",
        "reflection/delete",
        "account/delete",
    )
)
STATE = "/api/state"
IDENTITY = "/api/identity"
LOGOUT = "/api/logout"
TTL = 900
MAX_BODY = 16384
MAX_REPLY = 16 * 1024 * 1024
LIMIT = 120
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
DOMAIN = rf"(?:{LABEL}\.)+[a-z]{{2,63}}"
EMAIL = rf"[a-z0-9_.'+%\-]{{1,64}}@{DOMAIN}"
SAFE_HEADERS = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class Denied(Exception):
    def __init__(self, status=403):
        self.status = status


def require(ok, status=403):
    if not ok:
        raise Denied(status)


def unique(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs))
    return value


def parse(raw):
    result = json.loads(
        raw, object_pairs_hook=unique, parse_constant=lambda x: require(False)
    )
    require(type(result) is dict)
    return result


@dataclass(frozen=True)
class Invite:
    role: str
    pin: str | None


@dataclass(frozen=True)
class Policy:
    issuer: str
    audience: str
    host: str
    invites: dict
    revision: tuple

    @property
    def owner(self):
        return next((r.pin for r in self.invites.values() if r.role == "owner"), None)


def load_policy(path):
    """Only a privately owned, explicit policy can activate the listener."""
    path = Path(path).expanduser().absolute()
    require(path.resolve() == path)
    parent = path.parent.stat()
    require(parent.st_uid == os.getuid() and not parent.st_mode & 0o077)
    require(stat.S_ISREG(path.lstat().st_mode))
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        info = os.fstat(f.fileno())
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and not info.st_mode & 0o077
            and 0 < info.st_size <= 65536
        )
        raw = f.read(65537)
        require(len(raw) == info.st_size)
    obj = parse(raw)
    require(
        obj.keys() == {"enabled", "team", "audience", "host", "readers"}
        and obj["enabled"] is True
    )
    require(
        re.fullmatch(LABEL, obj["team"])
        and re.fullmatch(DOMAIN, obj["host"])
        and len(obj["host"]) <= 253
    )
    require(re.fullmatch("[A-Za-z0-9_-]{16,256}", obj["audience"]))
    require(type(obj["readers"]) is list and 1 <= len(obj["readers"]) <= 100)
    invites = {}
    pinned = set()
    for record in obj["readers"]:
        require(
            type(record) is dict
            and {"email", "role"} <= record.keys() <= {"email", "role", "principal"}
        )
        email = record["email"]
        role = record["role"]
        pin = record.get("principal")
        require(
            re.fullmatch(EMAIL, email)
            and email not in invites
            and role in ("owner", "tester")
        )
        if pin is not None:
            require(re.fullmatch("[a-f0-9]{64}", pin) and pin not in pinned)
            pinned.add(pin)
        invites[email] = Invite(role, pin)
    require(sum(r.role == "owner" for r in invites.values()) <= 1)
    revision = (info.st_dev, info.st_ino, info.st_ctime_ns, sha256(raw).hexdigest())
    return Policy(
        "https://" + obj["team"] + ".cloudflareaccess.com",
        obj["audience"],
        obj["host"],
        invites,
        revision,
    )


class Keys:
    """A fixed team URL, one bounded document, and no stale use on refresh failure."""

    def __init__(self, issuer, transport=None):
        self.url = issuer + "/cdn-cgi/access/certs"
        self.transport = transport
        self.lock = asyncio.Lock()
        self.entries = {}
        self.expires = 0.0
        self.retry = 0.0

    async def get(self, kid):
        async with self.lock:
            now = time.monotonic()
            if now >= self.expires:
                require(now >= self.retry, 503)
                self.retry = now + 15
                self.entries = {}
                async with httpx.AsyncClient(
                    transport=self.transport,
                    timeout=5,
                    trust_env=False,
                    follow_redirects=False,
                ) as client:
                    async with client.stream(
                        "GET", self.url, headers={"accept-encoding": "identity"}
                    ) as res:
                        require(
                            res.status_code == 200
                            and res.headers.get("content-encoding", "identity")
                            == "identity",
                            503,
                        )
                        raw = bytearray()
                        async for piece in res.aiter_bytes():
                            require(len(raw) + len(piece) <= 262144, 503)
                            raw.extend(piece)
                keys = parse(raw)["keys"]
                require(type(keys) is list and 1 <= len(keys) <= 16, 503)
                entries = {}
                for item in keys:
                    name = item["kid"]
                    require(
                        re.fullmatch("[A-Za-z0-9_=-]{1,256}", name)
                        and name not in entries
                    )
                    require(
                        item["kty"] == "RSA"
                        and item.get("alg", "RS256") == "RS256"
                        and item.get("use", "sig") == "sig"
                    )
                    require(
                        not set(item) & {"d", "p", "q", "dp", "dq", "qi", "oth", "k"}
                    )
                    key = jwt.PyJWK.from_dict(item, algorithm="RS256").key
                    require(2048 <= key.key_size <= 8192)
                    entries[name] = key
                self.entries = entries
                self.expires = now + 300
            require(kid in self.entries, 401)
            return self.entries[kid]


def principal(issuer, subject):
    return sha256((issuer + "\n" + subject).encode()).hexdigest()


async def authenticate(token, policy, keys):
    require(type(token) is str and len(token) <= 16384 and token.isascii(), 401)
    parts = token.split(".")
    require(
        len(parts) == 3 and all(re.fullmatch(r"[a-zA-Z0-9_-]+", p) for p in parts), 401
    )
    header = parse(jwt.utils.base64url_decode(parts[0].encode()))
    require(
        header.get("alg") == "RS256"
        and header.get("typ", "JWT") == "JWT"
        and set(header) <= {"alg", "kid", "typ"},
        401,
    )
    kid = header.get("kid")
    require(type(kid) is str and re.fullmatch("[A-Za-z0-9_=-]{1,256}", kid), 401)
    key = await keys.get(kid)
    parse(jwt.utils.base64url_decode(parts[1].encode()))
    claims = jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        issuer=policy.issuer,
        audience=policy.audience,
        options={
            "require": ["iss", "aud", "sub", "iat", "nbf", "exp", "type", "email"]
        },
    )
    require(
        claims["aud"] in (policy.audience, [policy.audience])
        and claims["iss"] == policy.issuer
        and claims["type"] == "app",
        401,
    )
    require(
        all(type(claims[k]) is int for k in ("iat", "nbf", "exp"))
        and max(claims["iat"], claims["nbf"]) < claims["exp"],
        401,
    )
    require(
        not set(claims)
        & {"common_name", "service_token_id", "service_token", "client_id"}
        and claims.get("email_verified", True) is True,
        401,
    )
    email = claims["email"]
    subject = claims["sub"]
    require(
        type(email) is str
        and email.isascii()
        and type(subject) is str
        and re.fullmatch(r"[A-Za-z0-9:_.@-]{1,256}", subject),
        401,
    )
    address = email.lower()
    require(address in policy.invites)
    invite = policy.invites[address]
    pid = principal(policy.issuer, subject)
    require(not invite.pin or hmac.compare_digest(invite.pin, pid))
    require(not any(p.pin == pid for e, p in policy.invites.items() if e != address))
    return pid, invite, address, claims["exp"]


def one(headers, key, required=False):
    values = headers.getlist(key)
    require(len(values) == 1 if required else len(values) <= 1)
    return values[0] if values else None


def boundary(req, policy):
    h = req.headers
    require(
        req.client
        and req.client.host == "127.0.0.1"
        and one(h, "host", True) == policy.host
    )
    proto = one(h, "x-forwarded-proto")
    visitor = one(h, "cf-visitor")
    require(
        proto in (None, "https")
        and (visitor is None or parse(visitor) == {"scheme": "https"})
    )
    require(
        req.scope.get("scheme") == "https" or (proto == "https" and visitor is not None)
    )
    path = req.scope["path"]
    require(
        req.scope["raw_path"] == path.encode("ascii") and not req.scope["query_string"]
    )
    require(
        (req.method == "GET" and path in GET | {IDENTITY})
        or (req.method == "POST" and path in POST | {LOGOUT}),
        404,
    )
    require("transfer-encoding" not in h and "content-encoding" not in h)
    require(
        not any(
            k.startswith(("cf-access-client-", "x-study-")) and k != "x-study-token"
            for k in h
        )
    )
    origin = one(h, "origin")
    require(
        origin in (None, "https://" + policy.host)
        and (
            one(h, "sec-fetch-site") in (None, "none", "same-origin")
            or (
                req.method == "GET"
                and path in ("/", "/index.html", IDENTITY)
                and one(h, "sec-fetch-mode") == "navigate"
                and one(h, "sec-fetch-dest") == "document"
            )
        )
    )
    length = one(h, "content-length")
    if req.method == "POST":
        require(
            origin == "https://" + policy.host
            and one(h, "content-type", True).strip().lower()
            in ("application/json", "application/json; charset=utf-8")
        )
        require(
            length
            and re.fullmatch("[0-9]{1,5}", length)
            and 2 <= int(length) <= MAX_BODY,
            413,
        )
    else:
        require(length in (None, "0"))
    return path


@dataclass(frozen=True)
class Session:
    identity: tuple
    token: str
    expires: float


def cookie(req):
    raw = one(req.headers, "cookie") or ""
    values = [
        s.strip().partition("=")[2]
        for s in raw.split(";")
        if s.strip().partition("=")[0].strip() == COOKIE
    ]
    require(
        not values or (len(values) == 1 and re.fullmatch("[0-9a-f]{64}", values[0]))
    )
    return values[0] if values else None


class Gateway:
    def __init__(self, path, secret, jwks_transport, upstream_transport):
        self.path = path
        self.secret = secret
        self.upstream = upstream_transport
        self.sessions = {}
        self.rates = defaultdict(deque)
        self.revision = None
        self.keys = None
        self.initial = load_policy(path) if path else None
        if path:
            require(type(secret) is str and re.fullmatch("[!-~]{32,256}", secret))

    def policy(self):
        if not self.path:
            raise Denied(503)
        try:
            policy = load_policy(self.path)
            require(
                (policy.issuer, policy.host, policy.audience, policy.owner)
                == (
                    self.initial.issuer,
                    self.initial.host,
                    self.initial.audience,
                    self.initial.owner,
                ),
                503,
            )
        except Exception:
            self.sessions.clear()
            self.revision = None
            raise Denied(503) from None
        if policy.revision != self.revision:
            self.sessions.clear()
            self.revision = policy.revision
        return policy

    def limit(self, pid):
        now = time.monotonic()
        q = self.rates[pid]
        while q and q[0] <= now - 60:
            q.popleft()
        require(len(q) < LIMIT, 429)
        q.append(now)

    async def handle(self, req):
        policy = self.policy()
        path = boundary(req, policy)
        token = one(req.headers, "cf-access-jwt-assertion")
        require(token, 401)
        pid, invite, email, expiry = await authenticate(token, policy, self.keys)
        self.limit(pid)
        require(self.policy() == policy)
        if path == IDENTITY:
            return JSONResponse(
                dict(principal=pid, ready=invite.role != "owner" or bool(invite.pin))
            )
        require(invite.role != "owner" or invite.pin == pid)
        identity = (pid, invite.role, email)
        sid = cookie(req)
        now = time.time()
        for key in list(self.sessions):
            if self.sessions[key].expires <= now:
                del self.sessions[key]
        state = self.sessions.get(sid)
        if sid is not None and (not state or state.identity != identity):
            return expired()
        if path == STATE and not state:
            own = [k for k, v in self.sessions.items() if v.identity == identity]
            if len(own) >= 4:
                del self.sessions[own[0]]
            require(len(self.sessions) < 512, 429)
            sid = secrets.token_hex(32)
            state = self.sessions[sid] = Session(
                identity, secrets.token_hex(32), min(now + TTL, expiry)
            )
        if path.startswith("/api/"):
            require(state, 401)
        body = None
        if req.method == "POST":
            csrf = one(req.headers, "x-study-token", True)
            require(hmac.compare_digest(csrf.encode(), state.token.encode()))
            body = bytearray()
            async for part in req.stream():
                require(len(body) + len(part) <= MAX_BODY, 413)
                body.extend(part)
            require(len(body) == int(req.headers["content-length"]))
            value = parse(body)
            if path == LOGOUT:
                require(value == {})
                self.sessions.pop(sid, None)
                return expired(200)
        require(self.policy() == policy and expiry > time.time())
        if state:
            require(
                self.sessions.get(sid) == state and state.expires > time.time(), 401
            )
        headers = {
            "X-Study-Gateway": self.secret,
            "X-Study-Principal": pid,
            "X-Study-Role": invite.role,
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        async with httpx.AsyncClient(
            transport=self.upstream,
            trust_env=False,
            follow_redirects=False,
            timeout=180,
        ) as client:
            headers["Accept-Encoding"] = "identity"
            async with client.stream(
                req.method,
                UPSTREAM + path,
                headers=headers,
                content=bytes(body) if body is not None else None,
            ) as upstream:
                require(
                    upstream.headers.get("content-encoding", "identity") == "identity",
                    502,
                )
                content = bytearray()
                async for part in upstream.aiter_bytes():
                    require(len(content) + len(part) <= MAX_REPLY, 502)
                    content.extend(part)
        require(self.policy() == policy and expiry > time.time())
        if state:
            require(
                self.sessions.get(sid) == state and state.expires > time.time(), 401
            )
        if not 200 <= upstream.status_code < 300:
            return JSONResponse(
                {"error": "request_rejected"},
                upstream.status_code if 400 <= upstream.status_code < 500 else 502,
            )
        if path.startswith("/api/"):
            require(
                upstream.headers.get("content-type", "").split(";")[0]
                == "application/json",
                502,
            )
            result = parse(content)
            if path == STATE:
                require(
                    result.get("mode") == "gateway"
                    and result.get("role") == invite.role
                    and result.get("token") == "",
                    502,
                )
                result["token"] = state.token
            reply = JSONResponse(result)
            if path == "/api/account/delete" or (
                path == "/api/consent" and result.get("consent") is False
            ):
                for key, session in list(self.sessions.items()):
                    if session.identity == identity:
                        del self.sessions[key]
                reply.delete_cookie(
                    COOKIE, path="/", secure=True, httponly=True, samesite="strict"
                )
            if path == STATE:
                reply.set_cookie(
                    COOKIE,
                    sid,
                    max_age=max(1, int(state.expires - time.time())),
                    path="/",
                    secure=True,
                    httponly=True,
                    samesite="strict",
                )
            return reply
        return Response(
            bytes(content), headers={"Content-Type": upstream.headers["content-type"]}
        )


def expired(status=401):
    reply = JSONResponse(
        {"ok": True} if status == 200 else {"error": "session_expired"}, status
    )
    reply.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return reply


def create_app(
    config_path=None,
    *,
    gateway_secret=None,
    jwks_transport=None,
    upstream_transport=None,
    startup_policy=None,
):
    app = FastAPI(
        openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False
    )
    gate = Gateway(config_path, gateway_secret, jwks_transport, upstream_transport)
    if startup_policy is not None:
        require(gate.initial == startup_policy)
    if gate.initial:
        gate.keys = Keys(gate.initial.issuer, jwks_transport)

    @app.middleware("http")
    async def check(req: Request, call_next):
        try:
            reply = await gate.handle(req)
        except Denied as exc:
            reply = JSONResponse({"error": "denied"}, exc.status)
        except jwt.PyJWTError:
            reply = JSONResponse({"error": "invalid_identity"}, 401)
        except httpx.HTTPError:
            reply = JSONResponse({"error": "unavailable"}, 503)
        except Exception:
            reply = JSONResponse({"error": "denied"}, 403)
        reply.headers.update(SAFE_HEADERS)
        return reply

    return app
