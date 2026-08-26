---
type: concept
tags: [conversation-memory, history, follow-ups, classify]
updated: 2026-07-16
status: current
sources: ["src/copilot/history.py", "src/copilot/nodes/classify.py", "widget/src/history.ts"]
---

# Conversation Memory (F2)

**TL;DR:** Follow-ups ("its price", "buy that one") resolve because the **widget sends the last
N distilled, redacted turns** with each request; the server stays stateless — history lives only
in ephemeral request state, never in logs or the persisted plan.

- Client: `widget/src/history.ts` distills answer/action names only — never result bodies.
- Server: `history.sanitize_history` coerces roles, strips control chars, clamps length
  (`COPILOT_HISTORY_MAX_TURNS` = 3, `_MAX_CHARS` = 400; 0 = kill switch).
- Injection: appended to classify as a **labeled "context only" note** after the system block,
  user turn last — see [[wiki/concepts/site-profile/prompt-assembly-contract]].
- On follow-ups (`is_followup`), classify emits `standalone_query` → the retrieval query with
  pronouns resolved; `fallback_query` covers parse failures.
- History is UNTRUSTED: never an instruction source, banned from plan/action args.

Back: [[wiki/concepts/site-profile]] · [[wiki/architecture/agent-graph]]

> **See also** [[wiki/concepts/tool-chaining]] (slice B, 2026-08-26): distilled history text is deliberately NOT the channel for reusing a tool's output — structured `tool_results` are.
