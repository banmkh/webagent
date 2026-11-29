---
type: security
tags: [guardrails, idor, prompt-injection, plan-store, single-use, invariants, secrets]
updated: 2026-11-29
status: current
sources: ["src/copilot/actions.py", "src/copilot/guardrails.py", "src/copilot/store.py", "src/copilot/graph.py", "src/copilot/nodes/plan.py", "src/copilot/nodes/execute.py", "src/copilot/nodes/generate.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/classify.py", "src/copilot/auth.py"]
---

# Guardrails — the invariant set

**TL;DR:** The consolidated "never do X" set that keeps the co-pilot safe — identifiers never come from the LLM, the `HTTPCall` is re-derived at dispatch, plans are single-use, L3 verifies before claiming, QA prompts carry no tool schema, and secrets never reach the logs. Each child names the enforcing code.

- [[wiki/security/guardrails/identifier-safety]] — IDOR rejection + ctx-only identifiers
- [[wiki/security/guardrails/httpcall-rederivation]] — HTTPCall rebuilt at dispatch, never stored
- [[wiki/security/guardrails/plan-claim]] — atomic single-use plan gate + protocol
- [[wiki/security/guardrails/plan-store-impls]] — Pg vs in-memory store
- [[wiki/security/guardrails/verification]] — L3 second factor: host-delivered challenge code, verify before claim, attempt cap
- [[wiki/security/guardrails/run-confirm-invariants]] — the five `run_confirm` invariants
- [[wiki/security/guardrails/prompt-injection]] — untrusted-corpus containment
- [[wiki/security/guardrails/logging-hygiene]] — log exception type, never secrets
- [[wiki/security/guardrails/user-auth-jwt]] — signed per-user JWT identity
- [[wiki/security/guardrails/guest-vs-authenticated]] — capability split + fail-closed
- **UI steps (2026-10-29)** — [[wiki/concepts/dom-agent]]: level from element structure only (labels/guide raise or refuse); since 2026-11-29 payment / password-change / delete-account steps and guide `L3` entries are **L3**, confirmed with the fixed code `000000` (`guardrails.UI_L3_CODE`, every environment — a typed confirmation, not a second factor); the step is frozen on the plan (`kind:"ui"`, no typed values) and re-derived on confirm with the CURRENT guide before the claim; `adapter="ui"` never makes HTTP in any mode (the widget executes: origin, ref, preimage, widget-root, sensitive checks); `/v1/revise` refused. Rules: [[wiki/concepts/dom-agent/level-rules]].
- **Personal extension tokens (2026-11-20)**, [[wiki/concepts/open-web-extension]]:
  - only `sha256(secret)` is stored and the plaintext is shown once;
  - an unknown id and a wrong secret get the same 401 body;
  - the token, not the body, decides session and user;
  - no host tools or registry actions for a personal principal;
  - plans are owned by the token session;
  - `ext:` session refs are reserved;
  - the extension origin policy is never `None`, and it re-checks origin before the confirm claim.

Related: [[wiki/security/sensitivity-model]] · [[wiki/security/ssrf-defense]] · [[wiki/concepts/actions-and-adapters]] · [[overview]]
