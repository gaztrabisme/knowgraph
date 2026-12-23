"""There is no public listener. Gateway mode is a separate authenticated loopback origin."""

from __future__ import annotations

import argparse
import hmac
import os
from pathlib import Path
import re
import secrets
import threading
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .partner import Partner, simplified, home_dir
from .goose import local_only
from .conversations import Conversations, CONSENT, DEFAULTS
from .memory import Memory
from . import regression
from .study_evidence import available

PRINCIPAL = re.compile("[a-f0-9]{32,64}")
ASSETS = {
    "index.html": "text/html",
    "styles.css": "text/css",
    "app.js": "text/javascript",
    "worker.js": "text/javascript",
    "manifest.webmanifest": "application/manifest+json",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
    "apple-touch-icon.png": "image/png",
}
OWNER_ONLY = {
    "/api/admin",
    "/api/admin/reader",
    "/api/admin/replay",
    "/api/admin/decision",
    "/api/trace",
    "/api/trace/delete",
    "/api/trace/purge",
    "/api/replay",
    "/api/decide",
    "/api/consolidate",
}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Turn(Input):
    text: str = Field(min_length=1, max_length=1500)
    defer: StrictBool = False
    lang: Literal["vi", "en"] = "vi"
    work: Literal["auto", "all", "zhuan-falun"] = "auto"
    passages_only: StrictBool = False
    clarification_id: str | None = Field(default=None, min_length=1, max_length=160)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)
    reply_to: str | None = Field(default=None, min_length=1, max_length=64)
    profile: Literal["hybrid", "structure", "legacy"] = "legacy"
    include_chinese: StrictBool = False
    include_english: StrictBool = False


class Decision(Input):
    id: str = Field(min_length=1, max_length=160)
    approve: StrictBool


class Query(Input):
    query: str = Field(default="", max_length=250)


class Thread(Input):
    conversation_id: str = Field(min_length=1, max_length=64)


class Reference(Thread):
    turn_id: str = Field(min_length=1, max_length=64)


class Citation(Reference):
    passage_id: str = Field(min_length=1, max_length=400)


class Bookmark(Citation):
    save: StrictBool


class Feedback(Reference):
    defer: StrictBool = False
    passage_id: str | None = Field(default=None, min_length=1, max_length=400)
    flag: Literal[
        "irrelevant",
        "missing",
        "context",
        "wrong_source",
        "helpful",
        "correction",
        "segmentation",
        "ranking",
        "alignment",
        "intent",
        "response",
        "quality",
    ]
    text: str = Field(default="", max_length=1500)
    refine: StrictBool = False


class Trace(Thread):
    trace_id: str = Field(min_length=1, max_length=64)


class Consent(Input):
    accept: StrictBool
    version: str | None = Field(default=None, max_length=48)


class Preferences(Input):
    display_name: str = Field(default="", max_length=70)
    profile: Literal["hybrid", "structure", "legacy"] = "legacy"
    lang: Literal["vi", "en"] = "vi"
    include_english: StrictBool = False
    include_chinese: StrictBool = False
    passages_only: StrictBool = False
    work: Literal["auto", "all", "zhuan-falun"] = "auto"


class Reflection(Input):
    text: str = Field(min_length=1, max_length=1500)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)
    turn_id: str | None = Field(default=None, min_length=1, max_length=64)


class Note(Input):
    id: str = Field(min_length=1, max_length=64)


class ReviewCase(Note):
    case_id: str = Field(min_length=1, max_length=64)
    approve: StrictBool


class Delete(Input):
    confirm: StrictBool


def _principal(headers, secret, pin):
    for name in ("x-study-principal", "x-study-role", "x-study-gateway"):
        if len(headers.getlist(name)) != 1:
            return None
    role = headers["x-study-role"]
    pid = headers["x-study-principal"]
    if (
        role not in ("tester", "owner")
        or not PRINCIPAL.fullmatch(pid)
        or not hmac.compare_digest(headers["x-study-gateway"].encode(), secret.encode())
        or pin
        and (role == "owner") != (pid == pin)
    ):
        return None
    return role, pid


def workspace(home, role, pid):
    root = home / "readers" / role / pid
    for path in (home / "readers", home / "readers" / role, root):
        if path.resolve() != path or path.is_symlink():
            raise ValueError("Invalid private workspace")
        path.mkdir(exist_ok=True, mode=0o700)
        if (
            not path.is_dir()
            or path.stat().st_uid != os.getuid()
            or path.stat().st_mode & 0o077
        ):
            raise ValueError("Invalid private workspace")
    return root


def create_app(
    partner=None, port=8787, *, gateway_secret=None, gateway_owner=None, home=None
):
    app = FastAPI(
        openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False
    )
    remote = gateway_secret is not None
    if remote and (
        not isinstance(gateway_secret, str)
        or not re.fullmatch("[!-~]{32,256}", gateway_secret)
        or gateway_owner
        and not PRINCIPAL.fullmatch(gateway_owner)
    ):
        raise ValueError("Gateway configuration rejected")
    root = Path(home or (partner.home if partner else home_dir())).resolve()
    owner = partner or (None if remote else Partner(root))
    static = Path(__file__).parent / "static"
    host = f"127.0.0.1:{port}"
    token = secrets.token_hex(32)
    lock = threading.RLock()

    @app.exception_handler(RequestValidationError)
    async def invalid(req, exc):
        return JSONResponse({"error": "invalid_input"}, 422)

    @app.middleware("http")
    async def boundary(req: Request, call_next):
        h = req.headers
        if (
            not req.client
            or req.client.host != "127.0.0.1"
            or h.getlist("host") != [host]
            or h.get("origin", "http://" + host) != "http://" + host
            or h.get("sec-fetch-site", "none") not in ("none", "same-origin")
            or any(
                len(h.getlist(k)) > 1
                for k in (
                    "origin",
                    "sec-fetch-site",
                    "content-type",
                    "content-length",
                    "x-study-token",
                )
            )
            or "transfer-encoding" in h
        ):
            return JSONResponse({"error": "loopback_only"}, 403)
        req.state.role = "owner"
        req.state.pid = None
        if remote:
            identity = _principal(h, gateway_secret, gateway_owner)
            if not identity:
                return JSONResponse({"error": "unauthenticated"}, 401)
            req.state.role, req.state.pid = identity
            if req.url.path in OWNER_ONLY:
                return JSONResponse({"error": "local_only"}, 403)
        elif any(
            n in h for n in ("x-study-gateway", "x-study-principal", "x-study-role")
        ):
            return JSONResponse({"error": "gateway_disabled"}, 403)
        if req.method != "GET":
            if (
                req.method != "POST"
                or h.get("content-type", "").split(";")[0] != "application/json"
                or not remote
                and (
                    h.get("origin") != "http://" + host
                    or not hmac.compare_digest(
                        h.get("x-study-token", "").encode(), token.encode()
                    )
                )
            ):
                return JSONResponse({"error": "forbidden"}, 403)
            length = h.get("content-length", "")
            if (
                not length.isascii()
                or not length.isdigit()
                or len(length) > 5
                or int(length) > 16384
            ):
                return JSONResponse({"error": "size"}, 413)
        try:
            result = await call_next(req)
        except Exception:
            result = JSONResponse({"error": "local_operation_failed"}, 503)
        result.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'",
            }
        )
        return result

    @app.get("/")
    def index():
        return FileResponse(static / "index.html")

    @app.get("/{asset}")
    def assets(asset: str):
        path = static / asset
        if asset not in ASSETS or not path.is_file() or path.is_symlink():
            raise HTTPException(404)
        return FileResponse(path, media_type=ASSETS[asset])

    def ledger(req):
        role, pid = req.state.role, req.state.pid
        if not remote:
            return Conversations(owner)
        base = root if pid == gateway_owner else workspace(root, role, pid)
        reader = Partner(
            root,
            memory=Memory(base / "personal"),
            retrieval=owner.retrieval if owner else None,
            select=owner.select if owner else None,
        )
        return Conversations(reader)

    def invoke(req, method, body=None, **extra):
        try:
            with lock:
                book = ledger(req)
                args = (
                    body.model_dump(exclude_unset=method == "preferences")
                    if body
                    else {}
                )
                args.update(extra)
                if (
                    req.state.role == "tester"
                    and method not in ("consent", "clear")
                    and not book.consent()["consent"]
                ):
                    raise HTTPException(403, "Consent required")
                if (
                    method not in {"turn", "replay", "feedback", "continue_turn"}
                    or method == "feedback"
                    and not args["refine"]
                ):
                    return getattr(book, method)(**args)
                book.protect_turn(req.state.role == "tester")
            return getattr(book, method)(**args)
        except ValueError:
            raise HTTPException(422, "Invalid or stale reference") from None

    @app.get("/api/state")
    def state(req: Request):
        with lock:
            tester = req.state.role == "tester"
            consent = invoke(req, "consent")["consent"] if tester else True

            def subset(rows, *keys):
                return [
                    {k: r[k] for k in keys}
                    for r in rows
                    if all(simplified(str(r[k])) for k in keys)
                ]

            queue = []
            if not remote and hasattr(owner.memory, "_db"):
                ledger(req)
                for case in regression.proposals(owner.memory):
                    evidence = case["observed"]
                    queue.append(
                        {
                            "id": "regression:" + case["id"],
                            "kind": "Private replay review",
                            "diff": f"{case['proposal']}\n"
                            f"{evidence['flag']} · {evidence['profile']} · turn {case['turn_id']}\n"
                            f"Original: {len(evidence['original'])} · corrected: {len(evidence['corrected'])} · replay: {len(evidence['replay'])}\n"
                            "Approval records a decision on this private case only. No index or prompt changes.",
                        }
                    )
            return {
                "token": "" if remote else token,
                "role": req.state.role,
                "mode": "gateway" if remote else "local",
                "consent": consent,
                "consent_required": tester and not consent,
                "consent_version": CONSENT,
                "preferences": invoke(req, "preferences")["preferences"]
                if consent and (remote or hasattr(owner.memory, "_db"))
                else DEFAULTS,
                "profiles": ["hybrid", "structure", "legacy"]
                if available(owner or ledger(req).owner)
                else ["legacy"],
                "questions": []
                if remote
                else subset(owner.memory.questions(), "id", "text"),
                "proposals": []
                if remote
                else subset(owner.memory.proposals(), "id", "kind", "diff") + queue,
                "history": []
                if remote
                else subset(
                    owner.memory.history(),
                    "concept",
                    "note",
                    "recorded_at",
                    "valid_from",
                    "passage_ids",
                ),
            }

    @app.post("/api/turn")
    def turn(req: Request, body: Turn):
        if not remote and (body.clarification_id or not hasattr(owner.memory, "_db")):
            with lock:
                try:
                    return owner.turn(
                        body.text,
                        body.lang,
                        body.clarification_id,
                        passages_only=body.passages_only,
                        work=body.work,
                    )
                except ValueError:
                    raise HTTPException(422, "Invalid text or stale question") from None
        return invoke(req, "turn", body)

    @app.post("/api/search")
    def search(req: Request, body: Turn):
        return invoke(req, "turn", body, passages_only=True)

    @app.post("/api/continue")
    def complete(req: Request, body: Reference):
        return invoke(req, "continue_turn", body)

    @app.post("/api/conversations")
    def conversations(req: Request, body: Query):
        return invoke(req, "conversations", body)

    @app.post("/api/conversation")
    def conversation(req: Request, body: Thread):
        return invoke(req, "conversation", body)

    @app.post("/api/conversation/delete")
    def delete(req: Request, body: Thread):
        return invoke(req, "delete", body)

    @app.post("/api/context")
    def context(req: Request, body: Citation):
        return invoke(req, "context", body)

    @app.post("/api/bookmark")
    def bookmark(req: Request, body: Bookmark):
        return invoke(req, "bookmark", body)

    @app.get("/api/bookmarks")
    def bookmarks(req: Request):
        return invoke(req, "bookmarks")

    @app.post("/api/feedback")
    def feedback(req: Request, body: Feedback):
        return invoke(req, "feedback", body)

    @app.post("/api/consent")
    def consent(req: Request, body: Consent):
        if req.state.role != "tester":
            raise HTTPException(403)
        return invoke(req, "consent", body)

    @app.post("/api/preferences")
    def preferences(req: Request, body: Preferences):
        return invoke(req, "preferences", body)

    @app.get("/api/reflections")
    def reflections(req: Request):
        return invoke(req, "reflections")

    @app.post("/api/reflection")
    def reflection(req: Request, body: Reflection):
        return invoke(req, "reflection", body)

    @app.post("/api/reflection/delete")
    def forget(req: Request, body: Note):
        return invoke(req, "forget", body)

    @app.post("/api/account/delete")
    def clear(req: Request, body: Delete):
        if not remote or req.state.pid == gateway_owner or not body.confirm:
            raise HTTPException(403)
        return invoke(req, "clear")

    @app.post("/api/trace")
    def trace(req: Request, body: Trace):
        return invoke(req, "trace", body)

    def review_reader(pid=None):
        from .reader_review import review

        with lock:
            try:
                return review(root, PRINCIPAL, pid)
            except ValueError:
                raise HTTPException(404, "Unknown reader") from None

    @app.post("/api/admin")
    def admin(body: Input):
        return review_reader()

    @app.post("/api/admin/reader")
    def reader(body: Note):
        return review_reader(body.id)

    def tester(pid):
        folder = root / "readers/tester" / pid / "personal"
        if (
            not PRINCIPAL.fullmatch(pid)
            or folder.resolve() != folder
            or not (folder / "memory.sqlite").is_file()
        ):
            raise ValueError("Unknown reader")
        return Memory(folder)

    @app.post("/api/admin/replay")
    def review_feedback(body: Note):
        try:
            mem = tester(body.id)
            reader = Partner(root, memory=mem, retrieval=owner.retrieval)
            return regression.review(mem, mem.root, owner=reader, tester=True)
        except ValueError:
            raise HTTPException(404, "No current review") from None

    @app.post("/api/admin/decision")
    def review_decision(body: ReviewCase):
        try:
            return {
                "ok": regression.decide(
                    tester(body.id), body.case_id, body.approve, tester=True
                )
            }
        except ValueError:
            raise HTTPException(404, "No current review") from None

    @app.post("/api/replay")
    def replay(req: Request, body: Trace):
        return invoke(req, "replay", body)

    @app.post("/api/trace/delete")
    def remove(req: Request, body: Trace):
        return invoke(req, "remove", body)

    @app.post("/api/trace/purge")
    def purge(req: Request, body: Input):
        return invoke(req, "purge")

    @app.post("/api/consolidate")
    def consolidate(body: Input):
        with lock:
            owner.consolidate()
            return {"ok": True}

    @app.post("/api/decide")
    def decide(body: Decision):
        with lock:
            if body.id.startswith("regression:"):
                return {
                    "ok": regression.decide(
                        owner.memory, body.id.split(":", 1)[1], body.approve
                    )
                }
            if not any(p["id"] == body.id for p in owner.memory.proposals()):
                raise HTTPException(409, "Stale proposal")
            return {"ok": owner.decide(body.id, body.approve)}

    if remote:
        app.router.routes[:] = [
            r for r in app.router.routes if r.path not in OWNER_ONLY
        ]
    return app


def main():
    local_only()
    import uvicorn

    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int)
    parser.add_argument("--gateway", action="store_true")
    args = parser.parse_args()
    port = args.port if args.port is not None else 8788 if args.gateway else 8787
    if not 1024 <= port <= 65535:
        parser.error("Choose a port between 1024 and 65535")
    key = os.environ.pop("KNOWGRAPH_GATEWAY_SECRET", "") if args.gateway else None
    pin = os.environ.pop("KNOWGRAPH_GATEWAY_OWNER", None) if args.gateway else None
    uvicorn.run(
        create_app(port=port, gateway_secret=key, gateway_owner=pin),
        host="127.0.0.1",
        port=port,
        proxy_headers=False,
        access_log=False,
        ws="none",
    )


if __name__ == "__main__":
    main()
