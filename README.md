# AI Co-pilot — Agent Brain (Slice 1)

Embeddable AI co-pilot for host websites. A FastAPI + LangGraph service exposing:

- `POST /v1/chat` — classify user message, plan action, route by sensitivity
- `POST /v1/confirm/{plan_id}` — confirm a pending L2/L3 plan (atomic single-use)
- `GET /healthz` — liveness probe

## Architecture

Three-tier sensitivity engine (server-authoritative):

| Level | Value | Behavior |
|---|---|---|
| L1_AUTONOMOUS | 1 | Execute immediately |
| L2_CONFIRM | 2 | Require explicit user confirmation |
| L3_CRITICAL | 3 | Require confirmation + second-factor code |

Sensitivity is a static field on each registered `Action`. The LLM cannot emit or downgrade it.

## Quick start

```sh
cp .env.example .env
# Edit .env to set OPENROUTER_API_KEY and HOST_API_BASE_URL
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
uvicorn copilot.app:app --reload
```

## Run tests

```sh
pytest -q
```

## Docker

```sh
docker compose up
```
