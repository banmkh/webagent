---
type: security
tags: [authentication, guest, fail-closed, rbac, capability-split]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/plan.py", "src/copilot/auth.py"]
---

# Guest vs authenticated — capability split + fail-closed

- **Capability split:** a guest (no/invalid/expired token) may use the question/RAG (docs) path only; `plan_node` refuses any action with `refusal_code=authentication_required` (`src/copilot/nodes/plan.py`), and `/v1/confirm` 401s a guest.
- **Fail-closed + opt-in:** any verification failure → guest. Gating is enforced only once `COPILOT_AUTH_PUBLIC_KEY` is configured (open dev otherwise), mirroring the service-token default. The LLM/classify never sets `authenticated` — it is set by the HTTP layer, the auth boundary.

Config keys: [[wiki/ops/configuration]] (`COPILOT_AUTH_PUBLIC_KEY` / `_PATH`, `COPILOT_AUTH_ISSUER`, `COPILOT_AUTH_AUDIENCE`, `COPILOT_AUTH_ALGORITHMS`). This is the first slice of the "Signed host identity → RBAC" roadmap item; role-based action allow-lists build on the verified `roles`.

JWT verify flow: [[wiki/security/guardrails/user-auth-jwt]].

Hub: [[wiki/security/guardrails]]
