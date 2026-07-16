---
type: concept
tags: [actions, narration, llm, untrusted-data]
updated: 2026-07-16
status: current
sources: ["src/copilot/narrate.py"]
---

# Result narration (`narrate.py`)

When `NARRATE_RESULTS` is on, a successful execution with a body gets ONE extra LLM call that turns the raw API data into a 1-3 sentence answer, emitted as `answer` alongside the structured `result` (which stays the source of truth — the widget renders the narration and collapses the data behind "Show data").

Guardrails: the narrator receives no action catalog/tools and an explicit untrusted-data rule (API bodies carry user-generated content); its output never re-enters classify/plan; any failure fails OPEN to the structured rendering. Payloads are trimmed (top-5 list items, 300-char strings) before prompting; output caps at `COPILOT_NARRATE_MAX_TOKENS` (160). Runs after the L1 `execute_node` and the L2/L3 `run_confirm` execution; failed steps are never narrated (they keep their exact `error_summary` text). Known limit: a small model can miscount trimmed lists (observed live: "you own two games" over a 12-item body) — presentation only, data unharmed.

↩ Hub: [[wiki/concepts/actions-and-adapters]]
