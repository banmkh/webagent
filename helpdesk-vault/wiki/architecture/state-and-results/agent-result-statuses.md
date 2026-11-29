---
type: architecture
tags: [result, status, wire-contract]
updated: 2026-11-29
status: current
sources: ["src/copilot/result.py"]
---

# The seven AgentResult statuses

Defined as constants and gathered into `_VALID_STATUSES` (`src/copilot/result.py:6`):

- `answered` — a KB answer (or an answered abstain) is in `answer`.
- `needs_clarification` — the agent could not map the request; a rephrase prompt is in `question`.
- `needs_confirmation` — an L2 action is staged and awaiting a plain confirm.
- `needs_verification` — an L3 action is staged and awaiting a second factor.
- `executed` — an action ran; the outcome is in `result`.
- `refused` — the agent declined (with a `refusal_code`).
- `blocked` — a policy hard-stop (e.g. L3 verification unavailable), also with a `refusal_code`.
- An L3 page step answers `needs_verification` with `plan.ui` and `plan.verification_channel:"ui_fixed_code"` (2026-11-29): the client asks for the fixed code `000000`.

Note the distinction, elaborated in [[wiki/concepts/abstain-and-critic]]: `needs_clarification`
comes **only** from the classify→outlier lane, whereas empty or below-bar retrieval produces an
**answered** abstain. Different signals with the same superficial "I can't help" feel.

← Back to [[wiki/architecture/state-and-results]]
