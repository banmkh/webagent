---
type: concept
tags: [manager, bounded-loop, deterministic, clamp]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/manager.py"]
---

# manager — deterministic, bounds the loop

`manager_node` (`src/copilot/nodes/manager.py:39`) is synchronous, uses **no LLM**, and is what makes the loop provably terminate.

- **`_clamp_int`** (`:30`) maps any non-int, bool, or out-of-`[1,5]` value to **0 (FAIL)** — a malformed or adversarial verdict can never pass by omission or type confusion.
- **The bar:** `above = answerable and groundedness >= EVAL_MIN and relevance >= EVAL_MIN`.
- **Decisions:** `send` when `above`; `regenerate` when below bar **and** `eval_attempts < EVAL_MAX_ATTEMPTS` — the manager **increments `eval_attempts` itself** (the single fact that bounds the loop); `abstain` when attempts exhausted, setting `status="answered"` + `ABSTAIN_ANSWER` (deliberately **NOT `needs_clarification`** — see [[wiki/concepts/abstain-and-critic/abstain-vs-clarification]]).
- Logs an `eval_decision` line with decision, scores, attempt count, correlation id.

On a `regenerate`, the loop returns to `generate`, which appends the critic's `reason` — first `_sanitize_reason`'d and labeled a system note — so the model improves without the reason ever being treated as user input ([[wiki/security/guardrails]]).

↩ Hub: [[wiki/concepts/abstain-and-critic]]
