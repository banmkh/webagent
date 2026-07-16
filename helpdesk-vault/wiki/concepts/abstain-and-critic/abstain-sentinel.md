---
type: concept
tags: [abstain, generate, sentinel, extractive-qa]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/generate.py"]
---

# Layer 2 — the generation `<ABSTAIN>` sentinel

If retrieval did clear the floor, `generate_node` (`src/copilot/nodes/generate.py:59`) does strict extractive QA reading **only** `message` + `rag_results`. Its system prompt instructs the model to answer from the CONTEXT only and, if the context cannot answer, to output exactly `<ABSTAIN>`. When the model returns `<ABSTAIN>` (or an empty string), the node abstains; otherwise it emits the answer plus citations. The prompt carries **no tool schema** (prompt-injection containment — see [[wiki/security/guardrails]]).

↩ Hub: [[wiki/concepts/abstain-and-critic]]
