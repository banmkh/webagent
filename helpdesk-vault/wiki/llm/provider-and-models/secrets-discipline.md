---
type: llm
tags: [secrets]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py"]
---

# Secrets Discipline

`llm.py` opens with the rule **"NEVER log the messages array or the API key."**
The messages array carries user content and retrieved knowledge; the key is a
bearer credential.

Errors are logged by **exception type only** — a habit reinforced after a
swallowed 402 once hid a real outage for hours (see
[[wiki/llm/failure-modes/downstream-symptom-map]]). This wiki is committed to a
public repo, so no real key value ever appears in a page, a log, or a test
fixture.

Part of [[wiki/llm/provider-and-models]].
