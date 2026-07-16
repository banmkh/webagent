---
type: concept
tags: [abstain, needs-clarification, diagnostic, triage]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/manager.py", "src/copilot/nodes/classify.py"]
---

# The key diagnostic: answered-abstain ≠ needs_clarification

These two look similar to a user ("I can't help with that") but are **different signals** with different causes, and conflating them hides bugs:

- **`needs_clarification`** comes **only** from the classify→outlier lane ([[wiki/architecture/agent-graph]]): the request did not map to any action or answerable question, so the agent asks the user to rephrase. It is a *routing* outcome.
- **An answered abstain** comes from the knowledge path: retrieval was empty/below-floor (layer 1), or generation/critic could not ground an answer (layer 2 / manager). Status is `answered` with `ABSTAIN_ANSWER`. It is a *knowledge-coverage* outcome.

When triaging "the bot won't answer X", first check **which** signal fired: a `needs_clarification` points at classification, an answered-abstain points at the knowledge base / retrieval floor.

↩ Hub: [[wiki/concepts/abstain-and-critic]]
