---
type: security
tags: [prompt-injection, untrusted-corpus, classify, sanitization]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/generate.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/classify.py"]
---

# Prompt-injection containment

The knowledge-QA path treats retrieved corpus text as **untrusted**:

- The `generate` and `evaluate` nodes carry **no action catalog and no tool schema** in their prompts — "even a malicious corpus chunk has nothing to invoke" (`src/copilot/nodes/generate.py`, `src/copilot/nodes/evaluate.py`).
- On a regenerate pass, the critic's `reason` is `_sanitize_reason`'d (control characters stripped, clamped to 300 chars) and appended as a **labeled system note** — it is never concatenated into the user text (`src/copilot/nodes/generate.py`). See [[wiki/concepts/abstain-and-critic]].
- The `classify` prompt forbids the model from emitting any `*_id`, `sensitivity`, or `risk` field, and only permits choosing an action when the request clearly maps to exactly one listed action (`src/copilot/nodes/classify.py`).

Hub: [[wiki/security/guardrails]]
