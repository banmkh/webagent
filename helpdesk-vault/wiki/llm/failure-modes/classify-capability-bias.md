---
type: llm
tags: [failure-modes, classify]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/classify.py"]
---

# (f) The Classify Capability-Question Bias

Capability questions like *"Can I sign up as an admin?"* were misread as
**actions**, found no catalog match, and fell through to `outlier`.

It is **model-dependent** — nemotron routed such questions correctly, gemini did
not. A classify prompt-rule fix (treat capability questions as questions, not
actions) is **queued for round 5** — see
[[wiki/llm/failure-modes/defenses-queued]].

Part of [[wiki/llm/failure-modes]].
