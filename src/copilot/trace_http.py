"""ASGI middleware: one `http.request` + one `http.response` trace event per HTTP call.

Pure ASGI (no BaseHTTPMiddleware) so streaming responses pass through untouched. When
COPILOT_TRACE is off it is a straight pass-through. It also makes the correlation id
authoritative: a request without `X-Correlation-ID` gets one injected into its headers, so
the endpoint, every graph node, every LLM call and the response share the same `cid`.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from copilot import trace

_MAX_BODY = 256 * 1024
_SKIP_PATHS = ("/healthz",)
_CID_HEADER = b"x-correlation-id"


def _summary(path: str, body: Any) -> tuple[dict, dict]:
    """(meta, content) highlights of a request body — the full body goes to `full` only."""
    if not isinstance(body, dict):
        return {}, {}
    hc = body.get("host_context") if isinstance(body.get("host_context"), dict) else {}
    meta: dict[str, Any] = {}
    content: dict[str, Any] = {}
    if "message" in body:
        content["message"] = body.get("message")
        meta["n_history"] = len(body.get("history") or [])
        meta["n_tool_results"] = len(body.get("tool_results") or [])
        meta["n_tools"] = len(body.get("tools") or [])
        meta["has_dom_snapshot"] = body.get("dom_snapshot") is not None
        snap = body.get("dom_snapshot")
        if isinstance(snap, dict):
            meta["n_elements"] = len(snap.get("elements") or [])
            content["page"] = {"url": snap.get("url"), "title": snap.get("title")}
        if body.get("tool_results"):
            content["tool_results"] = [
                {k: t.get(k) for k in ("tool_name", "ok", "plan_id", "source", "output")}
                for t in body["tool_results"] if isinstance(t, dict)
            ]
    if hc:
        meta["roles"] = hc.get("roles")
        content["page_url"] = hc.get("page_url")
    if path.startswith("/v1/confirm") or path.startswith("/v1/revise"):
        meta["has_code"] = bool(body.get("code") or body.get("verify_code"))
        if "args" in body:
            content["revised_args"] = body.get("args")
    return meta, content


def _response_summary(body: Any) -> tuple[dict, dict]:
    if not isinstance(body, dict):
        return {}, {}
    res = body.get("result") if isinstance(body.get("result"), dict) else body
    meta = {k: res.get(k) for k in ("status", "tool_name", "refusal_code", "plan_id", "sensitivity", "level")
            if res.get(k) not in (None, "")}
    if isinstance(body.get("error"), dict):
        meta["error_code"] = body["error"].get("code")
    content = {k: res.get(k) for k in ("answer", "question", "args", "tool_args", "citations", "consequences")
               if res.get(k) not in (None, "", [], {})}
    return meta, content


class TraceMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not trace.enabled() or scope.get("path") in _SKIP_PATHS:
            await self.app(scope, receive, send)
            return

        headers = list(scope.get("headers") or [])
        cid = next((v.decode("latin-1") for k, v in headers if k == _CID_HEADER), "")
        if not cid:
            cid = str(uuid.uuid4())
            headers.append((_CID_HEADER, cid.encode("latin-1")))
            scope = {**scope, "headers": headers}
        hmap = {k.decode("latin-1"): v.decode("latin-1", "replace") for k, v in headers}

        # Buffer the request body so it can be traced and then replayed to the app.
        chunks: list[bytes] = []
        more = True
        while more:
            msg = await receive()
            if msg["type"] != "http.request":
                break
            chunks.append(msg.get("body", b""))
            more = msg.get("more_body", False)
        raw = b"".join(chunks)
        replayed = False

        async def replay() -> dict:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": raw, "more_body": False}
            return await receive()

        body: Any = None
        if raw and len(raw) <= _MAX_BODY and "json" in hmap.get("content-type", ""):
            try:
                body = json.loads(raw)
            except ValueError:
                body = None
        hc = body.get("host_context") if isinstance(body, dict) and isinstance(body.get("host_context"), dict) else {}
        path = scope.get("path", "")
        token = trace.begin(
            cid=cid, path=path, method=scope.get("method"),
            session=hc.get("session_ref") or (body.get("session_ref") if isinstance(body, dict) else None),
            user=hc.get("user_ref"),
            client=hmap.get("x-copilot-client"),
        )
        t0 = time.monotonic()
        status = {"code": 0, "ctype": ""}
        resp_chunks: list[bytes] = []

        async def send_wrapper(message: dict) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message.get("status", 0)
                for k, v in message.get("headers") or []:
                    if k.lower() == b"content-type":
                        status["ctype"] = v.decode("latin-1")
            elif message["type"] == "http.response.body" and "json" in status["ctype"]:
                if sum(len(c) for c in resp_chunks) < _MAX_BODY:
                    resp_chunks.append(message.get("body", b""))
            await send(message)

        try:
            meta, content = _summary(path, body)
            trace.event("http.request", meta={
                "query": scope.get("query_string", b"").decode("latin-1")[:300],
                "body_bytes": len(raw),
                "client_ip": (scope.get("client") or ("", 0))[0],
                "user_agent": hmap.get("user-agent", "")[:200],
                **meta,
            }, content=content, full={"body": body if body is not None else None})
            await self.app(scope, replay, send_wrapper)
        except BaseException as exc:
            trace.event("http.error", meta={"error": type(exc).__name__,
                                            "latency_ms": round((time.monotonic() - t0) * 1000)},
                        content={"error_message": str(exc)[:500]})
            raise
        else:
            rbody: Any = None
            if resp_chunks:
                try:
                    rbody = json.loads(b"".join(resp_chunks))
                except ValueError:
                    rbody = None
            rmeta, rcontent = _response_summary(rbody)
            trace.event("http.response", meta={
                "status_code": status["code"], "latency_ms": round((time.monotonic() - t0) * 1000),
                "content_type": status["ctype"][:60], **rmeta,
            }, content=rcontent, full={"body": rbody})
        finally:
            trace.end(token)
