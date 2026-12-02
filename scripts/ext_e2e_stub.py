#!/usr/bin/env python3
"""Stub WebAgent backend for the extension e2e smoke (scripts/ext_e2e.py). Stdlib only.

Serves just what the extension calls — /v1/ext/me, /v1/events, /v1/chat, /v1/confirm/<id> — with
scripted replies chosen by the message text (`e2e:<scenario>`). No LLM: every reply is computed
from the snapshot the extension sent, so the smoke checks the extension, not a model. Every request
is recorded and served back at GET /stub/log; POST /stub/reset clears it.

Token: only `Bearer wa_pt_e2e_good` is accepted; anything else gets 401 invalid_token.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

GOOD_TOKEN = "wa_pt_e2e_good"
QUOTA = {"limit": 200, "used": 0, "resets_at": "2099-01-01T00:00:00Z"}


def _ref(snapshot: dict, label: str) -> dict | None:
    for el in snapshot.get("elements", []):
        if el.get("label", "").strip().lower() == label.lower():
            return el
    return None


def _card_element(el: dict, value: str | None = None) -> dict:
    keys = ("tag", "type", "role", "label", "href")
    return {"target": el["ref"], **{k: el.get(k, "") for k in keys}, "value": value}


class Stub:
    def __init__(self) -> None:
        self.log: list[dict] = []
        self.pending: dict[str, dict] = {}
        self.lock = threading.Lock()

    def reply(self, body: dict) -> dict:
        msg = body.get("message", "")
        snap = body.get("dom_snapshot") or {}
        k = len(body.get("tool_results") or [])
        scenario = msg.split("e2e:", 1)[1].split()[0] if "e2e:" in msg else ""
        done = lambda answer: {"status": "done", "answer": answer}  # noqa: E731

        if scenario == "nav":
            if k == 0 and (el := _ref(snap, "Go to cart")):
                return {"status": "execute", "tool_name": "ui_click", "args": {"target": el["ref"]}, "plan_id": "nav0"}
            return done(f"Now on {snap.get('url', '')}")
        if scenario == "card":
            if k == 0 and (el := _ref(snap, "Add to cart")):
                self.pending["card1"] = {"tool_name": "ui_click", "args": {"target": el["ref"]}}
                return {"status": "needs_confirmation", "chain": False, "plan": {
                    "plan_id": "card1", "action_name": "ui_click", "action_args": {"target": el["ref"]}, "sensitivity": 2,
                    "editable_args": [], "ui": {"tool": "ui_click", "page": "/ext-fixtures.html", "reason": "e2e confirm",
                                                "elements": [_card_element(el)]}}}
            return done("Confirmed step completed.")
        if scenario == "l3":
            # An L3 page step: the server asks for the fixed UI code (guardrails.UI_L3_CODE).
            if k == 0 and (el := _ref(snap, "Add to cart")):
                self.pending["l3"] = {"tool_name": "ui_click", "args": {"target": el["ref"]}, "code": "000000"}
                return {"status": "needs_verification", "chain": False, "plan": {
                    "plan_id": "l3", "action_name": "ui_click", "action_args": {"target": el["ref"]}, "sensitivity": 3,
                    "verification_required": True, "verification_channel": "ui_fixed_code", "consequences": ["Click"],
                    "editable_args": [], "ui": {"tool": "ui_click", "page": "/ext-fixtures.html", "reason": "danger_l3:e2e",
                                                "elements": [_card_element(el)]}}}
            return done("L3 step completed.")
        if scenario == "react":
            if k == 0 and (el := _ref(snap, "Your name")):
                return {"status": "execute", "tool_name": "ui_fill", "args": {"fields": [{"target": el["ref"], "value": "Lan"}]}, "plan_id": "r0"}
            return done("Filled.")
        if scenario == "slider":
            lo, hi = _ref(snap, "Point range (from)"), _ref(snap, "Point range (to)")
            if k == 0 and lo and hi:
                fields = [{"target": lo["ref"], "value": "0.5"}, {"target": hi["ref"], "value": "2"}]
                return {"status": "execute", "tool_name": "ui_fill", "args": {"fields": fields}, "plan_id": "sl0"}
            outcome = (body.get("tool_results") or [{}])[-1].get("output", {}).get("outcome", "")
            return done(f"{outcome} | now {(hi or {}).get('range', {}).get('now')}")
        if scenario == "menu":
            label = {0: "Kept menu", 1: "Queue it"}.get(k)
            if label and (el := _ref(snap, label)):
                return {"status": "execute", "tool_name": "ui_click", "args": {"target": el["ref"]}, "plan_id": f"mn{k}"}
            return done(" | ".join(r.get("output", {}).get("outcome", "") for r in body.get("tool_results") or []))
        if scenario == "deep":
            a, b = _ref(snap, "Shadow note"), _ref(snap, "Frame note")
            if k == 0 and a and b:
                fields = [{"target": a["ref"], "value": "from-shadow"}, {"target": b["ref"], "value": "from-frame"}]
                return {"status": "execute", "tool_name": "ui_fill", "args": {"fields": fields}, "plan_id": "d0"}
            return done("deep:" + ",".join(sorted(e["label"] for e in snap.get("elements", []) if e.get("frame") or e.get("in_shadow"))))
        if scenario == "more":
            if k == 0 and (el := _ref(snap, "Load more")):
                return {"status": "execute", "tool_name": "ui_click", "args": {"target": el["ref"]}, "plan_id": "m0"}
            outcome = (body.get("tool_results") or [{}])[-1].get("output", {}).get("outcome", "")
            return done(f"outcome: {outcome}")
        return done("ok")

    def confirm(self, plan_id: str, code: str = "") -> dict:
        step = self.pending.get(plan_id)
        if not step:
            return {"status": "refused", "refusal_code": "plan_not_found"}
        if "code" in step and code != step["code"]:
            return {"status": "blocked", "refusal_code": "verification_failed"}  # plan stays pending
        self.pending.pop(plan_id)
        return {"status": "execute", "plan_id": plan_id, "tool_name": step["tool_name"], "args": step["args"]}


def make_handler(stub: Stub) -> type[BaseHTTPRequestHandler]:
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None:  # quiet
            pass

        def _send(self, code: int, obj: Any) -> None:
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            try:
                return json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return {}

        def _record(self, body: dict) -> bool:
            auth = self.headers.get("Authorization", "")
            with stub.lock:
                stub.log.append({
                    "method": self.command, "path": self.path, "cid": self.headers.get("X-Correlation-ID", ""),
                    "authorized": auth == f"Bearer {GOOD_TOKEN}",
                    "body_has_token": "wa_pt_" in json.dumps(body),
                    "message": body.get("message", ""), "tool_results": len(body.get("tool_results") or []),
                    "url": (body.get("dom_snapshot") or {}).get("url", ""),
                    "code": body.get("code"),
                })
            return auth == f"Bearer {GOOD_TOKEN}"

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/stub/log":
                with stub.lock:
                    return self._send(200, stub.log)
            if self.path == "/healthz":
                return self._send(200, {"status": "ok"})
            ok = self._record({})
            if not ok:
                return self._send(401, {"error": {"code": "invalid_token", "message": "bad token"}})
            if self.path == "/v1/ext/me":
                return self._send(200, {"kind": "account", "username": "e2e", "quota": QUOTA, "history": True})
            self._send(404, {"error": {"code": "not_found", "message": self.path}})

        def do_POST(self) -> None:  # noqa: N802
            body = self._body()
            if self.path == "/stub/reset":
                with stub.lock:
                    stub.log.clear()
                    stub.pending.clear()
                return self._send(200, {"ok": True})
            ok = self._record(body)
            if not ok:
                return self._send(401, {"error": {"code": "invalid_token", "message": "bad token"}})
            if self.path == "/v1/events":
                return self._send(200, {"accepted": len(body.get("events") or [])})
            if self.path == "/v1/chat":
                return self._send(200, stub.reply(body))
            if self.path.startswith("/v1/confirm/"):
                return self._send(200, stub.confirm(self.path.rsplit("/", 1)[1], str(body.get("code") or "")))
            self._send(404, {"error": {"code": "not_found", "message": self.path}})

        def do_DELETE(self) -> None:  # noqa: N802
            self._record({})
            self._send(204, {})

    return H


def serve(port: int = 0) -> tuple[ThreadingHTTPServer, Stub]:
    stub = Stub()
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(stub))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, stub


if __name__ == "__main__":
    import sys

    s, _ = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    print(f"stub on http://127.0.0.1:{s.server_address[1]}")
    threading.Event().wait()
