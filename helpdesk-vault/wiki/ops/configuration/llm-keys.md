---
type: ops
tags: [ops, configuration, environment, secrets]
updated: 2026-07-16
status: current
sources: [".env.example", "src/copilot/config.py"]
---

# LLM Config

| Variable | Default | Purpose |
|----------|---------|---------|
| `OPENROUTER_API_KEY` | *(empty)* | API key for the LLM provider (OpenRouter). |
| `COPILOT_MODEL` | `openai/gpt-4o-mini` | RAG answerer, and fallback model for any role left unset. |
| `CLASSIFY_MODEL` | *(empty → `COPILOT_MODEL`)* | Model for the classify node. |
| `EVAL_MODEL` | *(empty → `COPILOT_MODEL`)* | Critic model; a *different family* decorrelates errors from the answerer. |
| `COPILOT_LLM_BASE_URL` | *(empty → OpenRouter)* | OpenAI-compatible backend override. Dev can point at `scripts/claude_llm_shim.py` (`http://host.docker.internal:8096/v1`) — headless Claude, **dev only**. |
| `COPILOT_MAX_TOKENS` | `768` | Per-request output token cap (keeps within free-tier ceilings). |
| `COPILOT_CLASSIFY_MAX_TOKENS` | `64` | Output cap for the classify call *only*, so routing survives a lower affordability ceiling than a full answer. Sized to fit `action_args` without truncating — see [[wiki/llm/failure-modes/defenses-shipped]]. |

Routing rationale: [[wiki/llm/provider-and-models/model-routing]].

Part of [[wiki/ops/configuration]].
