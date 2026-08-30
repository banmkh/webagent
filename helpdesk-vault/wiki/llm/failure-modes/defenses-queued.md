---
type: llm
tags: [failure-modes, ops, secrets]
updated: 2026-08-31
status: current
sources: ["src/copilot/llm.py", "src/copilot/nodes/classify.py"]
---

# Defenses — Queued & Standing Debt

**Queued (round 5):**

- `reasoning:exclude` request param, to stop reasoning-wrapped content from
  breaking strict-JSON parsing;
- safe response-shape logging (log the *shape* of a bad response, still never the
  content);
- the capability-question classify rule from
  [[wiki/llm/failure-modes/classify-capability-bias|(f)]] — the *assistant*-capability half
  shipped 2026-08-31 as [[wiki/concepts/capabilities-intent]]; the site-capability
  ("Can I sign up as X?") routing rule is still open.

**Standing debt:** rotate **and fund** the OpenRouter key — most of category
(a)/(b) disappears once the key is funded, which converts the whole class from
"intermittent mystery" to "normal paid API".

> No actual key value ever appears in this wiki, in logs, or in fixtures — the
> repo is public.

Part of [[wiki/llm/failure-modes]].
