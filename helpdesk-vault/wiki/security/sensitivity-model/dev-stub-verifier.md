---
type: security
tags: [verification, dev-stub, hard-refuse, fail-closed]
updated: 2026-11-29
status: current
sources: ["src/copilot/guardrails.py"]
---

# DevStubVerifier and the production hard-refuse

`DevStubVerifier(dev_code)` (`src/copilot/guardrails.py:38`) is explicitly **dev-only** ("Never use in production"): it accepts a code iff it is non-empty and equals the configured `DEV_VERIFY_CODE`.

(An L3 **page** step is different since 2026-11-29: it takes the fixed code `000000` in every mode, never the dev stub — see [[wiki/concepts/dom-agent/level-rules]].)

Critically, `run_confirm` does **not** fall back to the stub in production. When an L3 action is confirmed and `dev_mode` is false, it returns `blocked` with refusal code `verification_unavailable` — it refuses to execute a critical action rather than trust a dev stub. Only inside `dev_mode` does it construct a `DevStubVerifier` and call `enforce_verification`, and even then a failed verify yields `blocked` / `verification_failed` **without** claiming the plan.

Hub: [[wiki/security/sensitivity-model]]

> **Superseded (2026-08-26).** The stub is now a dev-mode *fallback* only. The real second factor is the per-plan host-delivered challenge code — see [[wiki/security/guardrails/verification]]. In host_delegated mode the production hard-refuse below no longer applies to plans that carry a challenge; it still applies to dispatch-mode and stream-issued plans.
