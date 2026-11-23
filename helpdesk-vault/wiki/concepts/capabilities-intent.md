---
type: concept
tags: [classify, capabilities, short-circuit, host-delegated, per-request-catalog, deterministic]
updated: 2026-11-23
status: current
sources: ["src/copilot/capabilities.py", "src/copilot/nodes/classify.py", "tests/test_capabilities.py"]
---

# Capabilities intent — "what can you do?" answered from the catalog

**TL;DR** — Since 2026-08-31 a "what can you do / what tools can I use?" message gets a
**deterministic** answer rendered from the action catalog the request was planned against:
the host's per-request `tools` (verbatim) or, without a catalog, the static registry filtered
by the caller's verified roles. Common phrasings short-circuit **before** the LLM (zero
tokens, works during an LLM outage), and the classify LLM has a `capabilities` category for
phrasings the regex misses. The list is never LLM-written.

## Why

Before this, the question was classified `question`, retrieved from the docs, and — because
the Q&A generator is deliberately built **without** the catalog (`generate.py`, so retrieved
text can never steer actions) — abstained with *"I don't have enough information in the
knowledge base…"*. Some models mislabelled it `action` → `outlier` instead
([[wiki/llm/failure-modes/classify-capability-bias|failure mode (f)]]). Either way the
planner *had* the exact list in the same request and threw it away.

## Mechanics

| Step | Where | Detail |
|---|---|---|
| Detect | `capabilities.detect` | Anchored regex, always about the assistant/its tools ("what can you do", "what tool that i can use", "which actions are available", "list the tools", "help"). "what can I do to get a refund?" / "help me buy a game" fall through. Runs after the greeting check in `classify_node`. |
| LLM route | classify prompt | New category line `capabilities` in the immutable Categories block; the model only **routes**, the reply is still rendered by us. Mid-chain (`tool_results`) it stays allowed but the regex is the same, so a chained message never trips it. |
| Scope | `capabilities.visible_actions` | Host-scoped `tools` → shown verbatim (a `roles` hint on a spec does not hide it — the host's list IS the permission, same rule as `plan_node`). Static registry → `allowed_roles` gate for verified callers only; open deployments show everything. Empty catalog → docs-only sentence. |
| Render | `capabilities.render` | Markdown grouped by tier — *Runs right away* (L1) / *Asks you to confirm first* (L2) / *Needs your confirmation and a verification code* (L3) — `**Humanized name** — description` (whitespace-collapsed, ≤140 chars), catalog order within a tier, closing "I can also answer questions from the site docs." |
| Result | `status: answered` | Ordinary answered card in the widget (`Markdown` renderer); `category: "capabilities"` in the state for observability. |

## What it is not

- Not a permission source: it *reads* the same scope the planner enforces
  ([[wiki/concepts/host-actions/per-request-catalog]]); it never widens or narrows it.
- Not a docs answer: nothing from the knowledge base is mixed in, so no retrieved chunk can
  add or rename a tool.

## Evidence

`tests/test_capabilities.py` (49): detect true/false sets, tier grouping + truncation,
host-scoped verbatim vs static role gate, no-LLM short-circuit, LLM-outage resilience, LLM
`capabilities` category, HTTP `/v1/chat` with a gamer catalog (static demo tools never leak),
guest with `tools: []` → docs-only. Prompt parity tests unchanged (the Categories block only
gained a line).

Related: [[wiki/concepts/tool-chaining]], [[wiki/llm/failure-modes]].

## Extension (2026-11-23)
With a DOM snapshot under the extension origin policy, `_capabilities_reply` returns `capabilities.EXTENSION_REPLY` (answer from the page with citations; operate the page, confirming submits/changes; hand secrets and CAPTCHAs to the user). The host catalog does not apply to an open-web page. Fixed replies are localized in `respond_node` (`copilot/i18n.py`).
