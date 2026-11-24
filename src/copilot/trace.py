"""Experiment trace log: one JSON line per event, for every request, agent step and LLM call.

Off by default. `COPILOT_TRACE` picks how much is written:

  off      nothing (production default; the pre-existing counts-only usage log is unaffected)
  meta     event kinds, ids, timings, statuses, levels, token/cost counts — no free text
  content  + user messages, answers, plans and args, retrieval hits, client event data
  full     + LLM prompts and completions, page snapshots, HTTP request/response bodies

`full` is a deliberate, operator-chosen exception to the "never log messages" rule in
llm.py: it exists for the experimental phase (live user testing) and must be announced to
testers. Even at `full`, secrets are never written: credential-like keys are dropped and
secret-looking strings are masked (`redact`).

Sink: `COPILOT_TRACE_LOG` (JSONL, size-rotated at COPILOT_TRACE_MAX_MB, keeps 5 files), plus
stdout when COPILOT_TRACE_STDOUT=true (e.g. `docker logs`). Never the Python logging stream. Every line carries `ts`, `event`, `cid` (request correlation id), `seq` (order within
the request), and the request's `session`/`user`/`path` when known. A request's context is
opened by the HTTP middleware (`begin`) and inherited by LangGraph nodes and LLM calls.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from contextvars import ContextVar, Token
from typing import Any

LEVELS = {"off": 0, "meta": 1, "content": 2, "full": 3}
META, CONTENT, FULL = 1, 2, 3

_LOGGER = logging.getLogger("copilot.trace")
_LOCK = threading.Lock()
_CTX: ContextVar[dict[str, Any] | None] = ContextVar("copilot_trace", default=None)
# Feedback-case collector: while set, every event is ALSO appended here at FULL detail (whatever
# COPILOT_TRACE says), so a later 👎 can keep exactly what the model saw. Memory only; see
# copilot.feedback_cases for how long it lives and when it is persisted.
_CASE: ContextVar[list[dict[str, Any]] | None] = ContextVar("copilot_trace_case", default=None)
CASE_EVENTS_MAX = 60

# Keys whose values are never written, at any level (matched case-insensitively, exact or
# as a suffix after "_" / "-", e.g. "auth_token", "x-copilot-challenge").
_SECRET_EXACT = frozenset({
    "authorization", "cookie", "set-cookie", "code", "otp", "pin", "x-copilot-challenge",
    "auth_bearer", "bearer", "token", "password", "secret",
})
_SECRET_SUFFIXES = (
    "token", "password", "passwd", "secret", "api_key", "apikey", "pepper", "cookie",
    "verify_code", "challenge_code", "verification_code", "invite_code",
)
_SECRET_RES = [
    (re.compile(r"\bwa_pt_[0-9a-f]{12}_[A-Za-z0-9_-]{20,}"), "[token]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), "[key]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[jwt]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [token]"),
    (re.compile(r"(?i)\b(password|passwd|mat ?khau|mật ?khẩu|otp|pin|token|secret|api[_-]?key)(\s*[:=]\s*|\s+(?:là|is)\s+)\S+"),
     r"\1\2[redacted]"),
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), lambda m: "[card]" if _luhn(m.group(0)) else m.group(0)),
]
_RESERVED = frozenset({"ts", "event", "seq", "cid", "path", "method", "session", "user", "client"})
_MAX_STR = {META: 200, CONTENT: 4000, FULL: 20000}


def _luhn(raw: str) -> bool:
    digits = [int(c) for c in raw if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _is_secret_key(key: str) -> bool:
    k = key.lower()
    return k in _SECRET_EXACT or any(k == s or k.endswith(("_" + s, "-" + s)) for s in _SECRET_SUFFIXES)


def mask_text(s: str) -> str:
    for rx, repl in _SECRET_RES:
        s = rx.sub(repl, s)
    return s


def redact(value: Any, level: int = FULL, _depth: int = 0) -> Any:
    """Drop secret keys, mask secret-looking strings, cap sizes. Never raises."""
    if _depth > 8:
        return "…"
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:200]:
            ks = str(k)
            out[ks] = "[redacted]" if _is_secret_key(ks) else redact(v, level, _depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        out_l = [redact(v, level, _depth + 1) for v in items[:200]]
        if len(items) > 200:
            out_l.append(f"… +{len(items) - 200} more")
        return out_l
    if isinstance(value, str):
        s = mask_text(value)
        cap = _MAX_STR.get(level, 4000)
        return s if len(s) <= cap else s[:cap] + f"… [+{len(s) - cap} chars]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return redact(str(value), level, _depth + 1)


def level() -> int:
    return LEVELS.get(os.environ.get("COPILOT_TRACE", "off").strip().lower(), 0)


def enabled(min_level: int = META) -> bool:
    return level() >= min_level or _CASE.get() is not None


def case_start() -> Token:
    """Start collecting this request's events (full detail, secrets masked) for a feedback case."""
    return _CASE.set([])


def case_end(token: Token) -> list[dict[str, Any]]:
    """Stop collecting; the events gathered since case_start."""
    events = _CASE.get() or []
    _CASE.reset(token)
    return events


def begin(**fields: Any) -> Token:
    """Open a request context (cid, path, session, user, source …) inherited by child tasks."""
    return _CTX.set({"seq": 0, **{k: v for k, v in fields.items() if v not in (None, "")}})


def update(**fields: Any) -> None:
    ctx = _CTX.get()
    if ctx is not None:
        ctx.update({k: v for k, v in fields.items() if v not in (None, "")})


def end(token: Token) -> None:
    _CTX.reset(token)


def current_cid() -> str:
    ctx = _CTX.get()
    return str(ctx.get("cid", "")) if ctx else ""


def event(kind: str, *, meta: dict | None = None, content: dict | None = None, full: dict | None = None) -> None:
    """Write one trace line. `meta` fields at level ≥ meta, `content` ≥ content, `full` ≥ full.
    Never raises (tracing must not break a request)."""
    lv = level()
    case = _CASE.get()
    if case is not None and len(case) < CASE_EVENTS_MAX:
        try:
            rec: dict[str, Any] = {"ts": round(time.time(), 3), "event": kind}
            for fields in (meta, content, full):
                if fields:
                    rec.update({k: v for k, v in redact(fields, FULL).items() if k not in _RESERVED})
            case.append(rec)
        except Exception as exc:  # pragma: no cover - defensive
            _LOGGER.warning("case event dropped (%s)", type(exc).__name__)
    if lv < META:
        return
    try:
        ctx = _CTX.get()
        line: dict[str, Any] = {"ts": round(time.time(), 3), "event": kind}
        if ctx is not None:
            ctx["seq"] = ctx.get("seq", 0) + 1
            line.update({k: v for k, v in ctx.items() if k != "seq"})
            line["seq"] = ctx["seq"]
        for fields, need, cap in ((meta, META, META), (content, CONTENT, CONTENT), (full, FULL, FULL)):
            if fields and lv >= need:
                # Reserved envelope keys (ts/event/cid/seq/…) are never overwritten by payload.
                line.update({k: v for k, v in redact(fields, cap).items() if k not in _RESERVED})
        _write(json.dumps(line, ensure_ascii=False, default=str))
    except Exception as exc:  # pragma: no cover - defensive
        _LOGGER.warning("trace event dropped (%s)", type(exc).__name__)


def _write(line: str) -> None:
    # Trace lines go ONLY to the dedicated trace file (or stdout when explicitly asked), never
    # into the application log stream — app logs keep their "no content" guarantee at every
    # trace level.
    if os.environ.get("COPILOT_TRACE_STDOUT", "").strip().lower() in ("1", "true", "yes"):
        print(line, flush=True)
    path = os.environ.get("COPILOT_TRACE_LOG", "").strip()
    if not path:
        return
    max_bytes = int(float(os.environ.get("COPILOT_TRACE_MAX_MB", "50")) * 1024 * 1024)
    with _LOCK:
        try:
            if os.path.exists(path) and os.path.getsize(path) > max_bytes:
                for i in range(4, 0, -1):  # .3→.4 … .1→.2, live file → .1
                    src = path if i == 1 else f"{path}.{i - 1}"
                    if os.path.exists(src):
                        os.replace(src, f"{path}.{i}")
        except OSError:
            pass
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def read_events(*, cid: str = "", session: str = "", since: float = 0.0, kinds: str = "",
                limit: int = 500) -> list[dict[str, Any]]:
    """Admin read-back: newest `limit` matching events from the current log file (oldest first).
    A `cid` ending in `*` is a prefix: `ext-<loop>*` returns every step of one extension turn."""
    path = os.environ.get("COPILOT_TRACE_LOG", "").strip()
    if not path or not os.path.exists(path):
        return []
    prefixes = tuple(k.strip() for k in kinds.split(",") if k.strip())
    out: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            if cid and not (str(ev.get("cid", "")).startswith(cid[:-1]) if cid.endswith("*") else ev.get("cid") == cid):
                continue
            if session and ev.get("session") != session:
                continue
            if since and ev.get("ts", 0) < since:
                continue
            if prefixes and not str(ev.get("event", "")).startswith(prefixes):
                continue
            out.append(ev)
    return out[-max(1, min(limit, 5000)):]


# ── LangGraph node tracing ─────────────────────────────────────────────────────

# State keys reported when a node changes them. Identity/credential keys (auth_bearer,
# host_context tokens, api_token) are never listed, and redact() would drop them anyway.
_NODE_META_KEYS = ("category", "status", "refusal_code", "action_name", "tool_name", "eval_decision",
                   "eval_attempts", "chain")
_NODE_CONTENT_KEYS = ("intent", "action_args", "tool_args", "question", "answer", "retrieval_query",
                      "citations", "guard_decision", "result")


def _node_summary(out: dict, before: dict) -> tuple[dict, dict, dict]:
    changed = lambda k: k in out and out.get(k) != before.get(k)  # noqa: E731
    meta = {k: out.get(k) for k in _NODE_META_KEYS if changed(k)}
    content = {k: out.get(k) for k in _NODE_CONTENT_KEYS if changed(k)}
    full: dict = {}
    plan = out.get("plan")
    if changed("plan") and isinstance(plan, dict):
        meta["sensitivity"] = plan.get("sensitivity")
        meta["adapter"] = plan.get("adapter")
        content["plan"] = {k: v for k, v in plan.items() if k not in ("body",)}
        full["plan_body"] = plan.get("body")
    if changed("rag_results"):
        hits = out.get("rag_results") or []
        meta["n_hits"] = len(hits)
        content["hits"] = [{"source": h.get("source"), "title": h.get("title"), "score": h.get("score")}
                           for h in hits if isinstance(h, dict)]
        full["hit_texts"] = [h.get("text") for h in hits if isinstance(h, dict)]
    if changed("eval"):
        content["eval"] = out.get("eval")
    ui = out.get("ui_action")
    if changed("ui_action") and ui is not None:
        spec = getattr(ui, "tool_spec", None) or (ui.get("tool_spec") if isinstance(ui, dict) else None)
        content["ui_action"] = {"name": getattr(ui, "name", None), "spec": spec}
    return meta, content, full


def traced_node(name: str, fn: Any) -> Any:
    """Wrap a LangGraph node so each run writes `node.<name>` (duration + what it changed)."""
    import asyncio
    import functools

    def _emit(state: Any, out: Any, t0: float, exc: BaseException | None) -> None:
        if not enabled():
            return
        meta: dict = {"duration_ms": round((time.monotonic() - t0) * 1000)}
        content: dict = {}
        full: dict = {}
        if exc is not None:
            meta.update(ok=False, error=type(exc).__name__)
            content["error_message"] = str(exc)[:500]
        elif isinstance(out, dict) and isinstance(state, dict):
            m, c, f = _node_summary(out, state)
            meta.update(m)
            content.update(c)
            full.update(f)
        if name == "classify" and isinstance(state, dict):
            content["message"] = state.get("message")
            meta["n_history"] = len(state.get("history") or [])
            meta["n_tool_results"] = len(state.get("tool_results") or [])
            meta["has_dom_snapshot"] = state.get("dom_snapshot") is not None
            snap = state.get("dom_snapshot")
            if isinstance(snap, dict):
                meta["n_elements"] = len(snap.get("elements") or [])
                content["page"] = {"url": snap.get("url"), "title": snap.get("title")}
                full["dom_snapshot"] = snap
        event(f"node.{name}", meta=meta, content=content, full=full)

    if asyncio.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def _async(state: Any, *a: Any, **kw: Any) -> Any:
            t0 = time.monotonic()
            try:
                out = await fn(state, *a, **kw)
            except BaseException as exc:
                _emit(state, None, t0, exc)
                raise
            _emit(state, out, t0, None)
            return out
        return _async

    @functools.wraps(fn)
    def _sync(state: Any, *a: Any, **kw: Any) -> Any:
        t0 = time.monotonic()
        try:
            out = fn(state, *a, **kw)
        except BaseException as exc:
            _emit(state, None, t0, exc)
            raise
        _emit(state, out, t0, None)
        return out
    return _sync
