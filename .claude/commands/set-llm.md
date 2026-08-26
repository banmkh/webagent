---
name: set-llm
description: "Repoint the copilot container's LLM backend (COPILOT_LLM_BASE_URL, optionally COPILOT_MODEL) in .env (the single source of truth) and recreate the container. Use when the user gives a new LLM endpoint URL — e.g. a rotated trycloudflare tunnel, a LAN llama.cpp server, or a shim — and says things like '/set-llm <url>', 'switch the LLM to X', 'new tunnel url', 'the endpoint changed'. Usage: /set-llm <base-url> [model] | /set-llm show"
---

# /set-llm — switch the copilot's LLM endpoint

Everything is done by `scripts/set_llm_endpoint.sh`; the command is a thin wrapper
around it. The script normalizes the URL (appends `/v1` if missing), probes
`<url>/models` first (refuses to touch config if unreachable — `--force` skips),
rewrites the `COPILOT_LLM_BASE_URL=` (and `COPILOT_MODEL=` if a second arg is given)
lines in `.env` (docker-compose.yml interpolates them; the override file must NOT set them), runs `docker compose up -d copilot`, and
verifies the container picked up the new value.

## Steps

1. **No args or `show`** → run `scripts/set_llm_endpoint.sh --show` and report.
2. **With a URL** → run:
   ```bash
   scripts/set_llm_endpoint.sh <base-url> [model]
   ```
   - Accept the URL exactly as the user gave it (http or https, with or without
     `/v1`). Only pass a model when the user names one — the existing
     `COPILOT_MODEL` is kept otherwise.
   - If the probe fails, tell the user the endpoint looks dead and ask whether to
     `--force` (do NOT force on your own).
3. **Smoke test** after a successful switch — wait for container health first
   (a recreate resets connections for a few seconds), then one authenticated
   Q&A request:
   ```bash
   until [ "$(docker inspect -f '{{.State.Health.Status}}' helpdesk-copilot-1)" = healthy ]; do sleep 2; done
   TOKEN=$(grep '^COPILOT_SERVICE_TOKEN=' .env | cut -d= -f2-)
   curl -sS -m 300 http://127.0.0.1:8095/v1/chat \
     -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
     -d '{"message":"What is this website about?","host_context":{"session_ref":"set-llm-smoke","page_url":"http://localhost:5173/"}}'
   ```
   Expect `"status": "answered"`. A `needs_clarification` on this exact question
   usually means the LLM call failed (check `docker logs helpdesk-copilot-1 --tail 20`
   for `classify LLM call failed`).
4. Report old → new URL and the smoke-test verdict in one short summary.

## Gotchas

- `.env` is **gitignored** — never commit it. `docker-compose.override.yml` (also untracked)
  must not carry `COPILOT_LLM_BASE_URL`/`COPILOT_MODEL` — an `environment:` entry there
  would silently shadow `.env`.
- trycloudflare hostnames rotate every tunnel restart; that's the main use case.
- Reasoning models (gemma-4-26B) need `COPILOT_CLASSIFY_MAX_TOKENS=3072` / `COPILOT_MAX_TOKENS=2048`
  in `.env` — the script never touches those lines.
- Rollback = run the command again with the previous URL (printed as `old:`).
