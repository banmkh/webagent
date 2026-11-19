"""Admin routes for personal extension tokens (open-web extension plan rev 2, §3.2).

  POST   /v1/admin/extension-tokens            mint (plaintext returned ONCE, Cache-Control: no-store)
  GET    /v1/admin/extension-tokens            list (never the hash or the secret)
  DELETE /v1/admin/extension-tokens/{token_id} revoke

Always mounted; with COPILOT_EXTENSION_ENABLED off every route answers FastAPI's default 404 body
({"detail": "Not Found"}) BEFORE authentication, so the surface is indistinguishable from an
unregistered path. With it on, the admin (service) token is required; a personal token is 401.
Built by a factory so this module never imports copilot.app.
"""

from __future__ import annotations

import json
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from copilot import trace
from copilot.config import load_config
from copilot.token_store import MAX_LABEL, USER_REF_PREFIX, USER_REF_RE


def _bad(message: str) -> JSONResponse:
    return JSONResponse(status_code=400, content={"error": {"code": "invalid_request", "message": message}})


def build_router(verify_admin_token: Callable[..., Awaitable[None]]) -> APIRouter:
    async def gate(authorization: str = Header("", alias="Authorization")) -> None:
        if not load_config().extension_enabled:
            raise HTTPException(status_code=404)  # default body {"detail": "Not Found"}
        await verify_admin_token(authorization)

    router = APIRouter(prefix="/v1/admin/extension-tokens", dependencies=[Depends(gate)])

    @router.post("")
    async def mint(request: Request) -> JSONResponse:
        try:
            body: Any = json.loads(await request.body() or b"{}")
        except ValueError:
            return _bad("body must be JSON")
        if not isinstance(body, dict):
            return _bad("body must be an object")
        user_ref = body.get("user_ref")
        label = body.get("label", "")
        ttl = body.get("ttl_days")
        if not isinstance(user_ref, str) or not USER_REF_RE.match(user_ref):
            return _bad("user_ref must match ^[A-Za-z0-9._@:-]{1,128}$")
        if not isinstance(label, str) or len(label) > MAX_LABEL:
            return _bad(f"label must be a string of at most {MAX_LABEL} characters")
        if ttl is not None and (not isinstance(ttl, int) or isinstance(ttl, bool) or not 1 <= ttl <= 365):
            return _bad("ttl_days must be an integer in [1, 365] or null")
        cfg = load_config()
        rec, plaintext = await request.app.state.token_store.create(
            USER_REF_PREFIX + user_ref, label, ttl if ttl is not None else cfg.extension_token_ttl_days
        )
        trace.event("admin.token_minted", meta={"token_id": rec.token_id}, content={"user_ref": rec.user_ref})
        pub = rec.public()
        return JSONResponse(
            status_code=201,
            headers={"Cache-Control": "no-store"},
            content={"token_id": rec.token_id, "token": plaintext, "user_ref": rec.user_ref, "label": rec.label,
                     "created_at": pub["created_at"], "expires_at": pub["expires_at"]},
        )

    @router.get("")
    async def list_tokens(request: Request) -> JSONResponse:
        rows = await request.app.state.token_store.list()
        return JSONResponse(content={"tokens": [r.public() for r in rows]}, headers={"Cache-Control": "no-store"})

    @router.delete("/{token_id}")
    async def revoke(token_id: str, request: Request) -> JSONResponse:
        if not await request.app.state.token_store.revoke(token_id):
            return JSONResponse(status_code=404, content={"error": {"code": "not_found", "message": "No such token"}})
        trace.event("admin.token_revoked", meta={"token_id": token_id})
        return JSONResponse(content={"token_id": token_id, "revoked": True})

    return router
