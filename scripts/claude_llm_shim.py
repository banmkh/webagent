#!/usr/bin/env python3
"""Local OpenAI-compatible LLM shim backed by headless Claude Code (`claude -p`).

DEV HARNESS ONLY — for the machine owner's own local development, powered by
their own Claude subscription. Never deploy this as the backend of a service
other people use; that is what a real API key (Anthropic API / funded
OpenRouter) is for.

The co-pilot speaks OpenAI chat-completions to COPILOT_LLM_BASE_URL. Point that
at this shim and every classify/generate/eval call is answered by `claude -p`:

    python3 scripts/claude_llm_shim.py            # listens on 0.0.0.0:8096
    # copilot env: COPILOT_LLM_BASE_URL=http://host.docker.internal:8096/v1

Notes:
- The incoming `model` field is IGNORED; the shim always uses CLAUDE_SHIM_MODEL
  (default "haiku" — right-sized for classify/answer, cheap on the subscription).
- `temperature`/`max_tokens` are accepted and ignored (the CLI does not expose
  them); the co-pilot's strict-JSON parsing tolerates fenced output.
- Binds 0.0.0.0 so the docker container can reach it via host.docker.internal.
  That also means your LAN can reach it — acceptable on a trusted home network,
  another reason this is dev-only.
- Each request = one `claude -p` subprocess (~5-10 s). Requests are handled on
  threads; the copilot's per-turn calls are sequential anyway.
"""

import json
import os
import subprocess
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("CLAUDE_SHIM_PORT", "8096"))
MODEL = os.environ.get("CLAUDE_SHIM_MODEL", "haiku")
TIMEOUT = int(os.environ.get("CLAUDE_SHIM_TIMEOUT", "90"))


def _flatten(messages: list[dict]) -> str:
    """Fold an OpenAI messages array into one prompt for `claude -p`.

    System content leads (headless -p has no separate system channel here);
    roles are labeled so multi-turn context stays intelligible.
    """
    parts: list[str] = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")
        if role == "system":
            parts.append(f"[System instructions]\n{content}")
        else:
            parts.append(f"[{role}]\n{content}")
    parts.append("Respond with ONLY the assistant reply (no preamble).")
    return "\n\n".join(parts)


def _call_claude(prompt: str) -> str:
    proc = subprocess.run(
        ["claude", "-p", prompt, "--model", MODEL],
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"claude -p exited {proc.returncode}: {proc.stderr[:200]}")
    return proc.stdout.strip()


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802 (stdlib naming)
        if not self.path.endswith("/chat/completions"):
            self._json(404, {"error": {"message": "not found", "code": 404}})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(length))
            content = _call_claude(_flatten(req.get("messages", [])))
            self._json(200, {
                "id": f"shim-{uuid.uuid4().hex[:12]}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": f"claude-shim/{MODEL}",
                "choices": [{
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": content},
                }],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            })
        except subprocess.TimeoutExpired:
            self._json(504, {"error": {"message": "claude -p timed out", "code": 504}})
        except Exception as exc:  # noqa: BLE001 — dev shim: map anything to a 500
            self._json(500, {"error": {"message": str(exc)[:300], "code": 500}})

    def _json(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):  # quiet default access log; errors still raise
        print(f"[shim] {self.address_string()} {fmt % args}")


if __name__ == "__main__":
    print(f"claude-llm-shim listening on 0.0.0.0:{PORT} (model={MODEL}) — DEV ONLY")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
