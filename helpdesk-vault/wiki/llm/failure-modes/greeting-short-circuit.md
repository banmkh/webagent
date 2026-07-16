---
type: llm
tags: [failure-modes, classify, ops]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/classify.py"]
---

# Greeting Short-Circuit (shipped)

A message that is wholly a greeting or sign-off now short-circuits **before** the
classify LLM call to a friendly *answered* reply, so a bare "hi" no longer yields
the cold "I didn't understand" clarification. Greetings cost **zero tokens** and
keep working during a full classify outage (they never touch the LLM).

When triaging, remember: only a *non-greeting* that still returns
`needs_clarification` implicates a classify failure — a greeting returning the
friendly reply is the healthy path, not a swallowed error. See
[[wiki/llm/failure-modes/downstream-symptom-map]].

Part of [[wiki/llm/failure-modes]].
