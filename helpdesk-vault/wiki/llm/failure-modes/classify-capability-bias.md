---
type: llm
tags: [failure-modes, classify]
updated: 2026-08-31
status: current
sources: ["src/copilot/nodes/classify.py"]
---

# (f) The Classify Capability-Question Bias

Capability questions like *"Can I sign up as an admin?"* were misread as
**actions**, found no catalog match, and fell through to `outlier`.

It is **model-dependent** — nemotron routed such questions correctly, gemini did
not.

**Resolved for assistant-capability questions (2026-08-31):** "what can you do / what tools
can I use?" now has its own `capabilities` category plus a pre-LLM regex short-circuit, and
the reply is rendered from the catalog — see [[wiki/concepts/capabilities-intent]]. The
narrower *site*-capability phrasing ("Can I sign up as an admin?") is still a docs
`question` and still depends on the model routing it correctly; that prompt-rule fix remains
queued — see [[wiki/llm/failure-modes/defenses-queued]].

Part of [[wiki/llm/failure-modes]].
