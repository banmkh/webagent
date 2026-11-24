"""Feedback cases: what the agent saw and did on a turn the user rated 👎.

Every extension chat step (personal token, cid ``ext-<loop>-s<k>``) is recorded in a small
in-memory ring (`CaseBuffer`): the request as received (message, history, tool results, the page
model the extension already masked), the result, and the step's trace events at full detail with
secrets masked (`trace.case_start`). Nothing is written anywhere unless that turn gets a 👎 with
``context: true`` — then the steps, plus the page as the user saw it when voting (sent by the
extension), become one row in ``ext_feedback_case``: admin-only, deleted after
``COPILOT_FEEDBACK_CASE_DAYS``, on an 👍 or an unticked box, and with the account's history.

Each stored step request is a valid ``/v1/chat`` body, so a case can be replayed offline
(``scripts/replay_case.py``).
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import OrderedDict
from typing import Any

from copilot import trace

TURN_RE = re.compile(r"^(ext-[A-Za-z0-9_-]{1,64})-s(\d{1,3})$")
BUFFER_TTL_S = 3 * 3600          # a vote can come a while after the answer
BUFFER_MAX_BYTES = 48 * 1024 * 1024
STEP_MAX_BYTES = 400 * 1024      # one step: request + result + events (JSON)
CASE_STEPS_MAX = 12
FINAL_PAGE_MAX_BYTES = 400 * 1024
_DROP_EVENT_KEYS = ("dom_snapshot",)  # already in the step request


def turn_of(cid: str) -> tuple[str, int] | None:
    """(turn_id, step) for an extension cid ``ext-<loop>-s<k>``; None otherwise."""
    m = TURN_RE.match(cid or "")
    return (m.group(1), int(m.group(2))) if m else None


def _size(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"))


def build_step(cid: str, request: dict, result: dict | None, events: list[dict]) -> dict:
    """One step record, masked and size-capped. The request keeps its /v1/chat shape."""
    req = trace.redact({k: v for k, v in request.items() if k != "host_context"}, trace.FULL)
    hc = request.get("host_context") or {}
    req["host_context"] = {k: hc[k] for k in ("page_url", "locale") if k in hc}
    evs = [{k: v for k, v in e.items() if k not in _DROP_EVENT_KEYS} for e in events]
    step = {"cid": cid, "ts": round(time.time(), 3), "request": req,
            "result": trace.redact(result, trace.FULL) if result is not None else None, "events": evs}
    while _size(step) > STEP_MAX_BYTES and step["events"]:
        step["events"].pop()            # LLM prompts go first; request and result stay whole
        step["events_truncated"] = True
    if _size(step) > STEP_MAX_BYTES:
        step["request"] = {"message": req.get("message", ""), "truncated": True}
    return step


class CaseBuffer:
    """Recent turns' steps, keyed (user_ref, turn_id). Bounded by age and total bytes; one
    process (the service runs a single uvicorn worker)."""

    def __init__(self, ttl_s: float = BUFFER_TTL_S, max_bytes: int = BUFFER_MAX_BYTES) -> None:
        self._ttl, self._max = ttl_s, max_bytes
        self._turns: OrderedDict[tuple[str, str], dict] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def add(self, user_ref: str, turn_id: str, step: dict) -> None:
        size = _size(step)
        with self._lock:
            key = (user_ref, turn_id)
            entry = self._turns.pop(key, None) or {"steps": [], "bytes": 0}
            if len(entry["steps"]) < CASE_STEPS_MAX:
                entry["steps"].append(step)
                entry["bytes"] += size
                self._bytes += size
            entry["t"] = time.monotonic()
            self._turns[key] = entry  # most recent last
            self._evict()

    def get(self, user_ref: str, turn_id: str) -> list[dict]:
        with self._lock:
            self._evict()
            entry = self._turns.get((user_ref, turn_id))
            return list(entry["steps"]) if entry else []

    def _evict(self) -> None:
        now = time.monotonic()
        while self._turns:
            key, entry = next(iter(self._turns.items()))
            if now - entry["t"] <= self._ttl and self._bytes <= self._max:
                break
            self._turns.pop(key)
            self._bytes -= entry["bytes"]


def parse_final_page(raw: Any) -> dict | None | str:
    """The page snapshot the extension sends with a 👎 (its own masked page model), or None, or an
    error message."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        return "final_page must be an object"
    if _size(raw) > FINAL_PAGE_MAX_BYTES:
        return "final_page is too large"
    return trace.redact(raw, trace.FULL)


def build_case(row: dict, steps: list[dict], final_page: dict | None, prior: dict | None) -> dict:
    """The stored case. A later vote on the same turn (reasons/note added) keeps the steps and
    page captured by the first one unless it brings new ones."""
    prior = prior or {}
    return {
        "turn_id": row["turn_id"], "origin": row["origin"], "outcome": row["outcome"],
        "client_version": row.get("client_version", ""),
        "steps": steps or prior.get("steps", []),
        "final_page": final_page if final_page is not None else prior.get("final_page"),
        "steps_missing": not (steps or prior.get("steps")),
    }
