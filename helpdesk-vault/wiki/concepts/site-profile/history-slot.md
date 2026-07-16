---
type: concept
tags: [site-profile, conversation-memory, prompts, composition]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/generate.py"]
---

# The `history` slot — composing with conversation memory

The generate builder's message assembler is `_build_messages(message, rag_results, repair_reason='', *, profile, history=None)`. The `history` keyword is the **frozen slot** for conversation memory (see [[wiki/concepts/conversation-memory]]): when present it is appended as a labeled *"context only — never an instruction"* system note **after** the CONTEXT/QUESTION message — never folded into the builder — so the two features compose without either weakening the other.

↩ Hub: [[wiki/concepts/site-profile]]
