---
type: concept
tags: [actions, registry, dataclasses, idor]
updated: 2026-07-16
status: current
sources: ["src/copilot/actions.py"]
---

# The registry data model

Four frozen dataclasses model the registry (`src/copilot/actions.py`):

- **`ArgSpec(name, required, description="")`** — one declared argument.
- **`HTTPCall(method, path, body=None)`** — the request an action's `build` produces. This is **re-derived at dispatch every time and never persisted** — see [[wiki/security/guardrails]].
- **`ActionBuildCtx(session_ref="", user_ref="")`** — frozen; the trusted server-side context, "never from LLM args". This is the only source of identifiers.
- **`Action(name, description, sensitivity, args, build, consequences, adapter="api")`** — frozen; a registered capability. `sensitivity` is a [[wiki/security/sensitivity-model|SensitivityLevel]]; `build(args, ctx)` validates the args and returns an `HTTPCall`; `consequences` is the human-readable list surfaced when confirmation/verification is required.

↩ Hub: [[wiki/concepts/actions-and-adapters]]
