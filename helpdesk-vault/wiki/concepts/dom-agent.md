---
type: concept
tags: [dom-agent, ui-steps, widget, sensitivity, ui-guide, webagent]
updated: 2026-10-29
status: current
sources: ["src/copilot/ui_agent.py", "src/copilot/nodes/plan.py", "src/copilot/graph.py", "widget/src/dom-snapshot.ts", "widget/src/dom-actions.ts", "widget/src/ui-agent.ts", "helpdesk-vault/plans/dom-agent-ui-steps.md"]
---

# DOM agent — the server plans one page step, the widget performs it

**TL;DR:** WebAgent's second execution path. The widget snapshots the page's interactive elements; the server plans ONE `ui_click` / `ui_fill` / `ui_select` on a ref from that snapshot, decides its level (L1, L2 or refused) from element *structure*, and the widget performs it in the user's own session. Off unless `COPILOT_UI_AGENT_ENABLED=true` + `data-ui-agent="true"` + a `dom_snapshot` is sent.

```
widget: takeSnapshot → POST /v1/chat {dom_snapshot, tool_results[0..k-1]}     (widget/src/ui-agent.ts:135)
server: bind_step → frozen Action{adapter:"ui"} → L1 execute | L2 needs_confirmation (plan.ui)
widget: executeUiStep (origin, ref alive, preimage, not widget, not sensitive) → next snapshot; stop at 8
confirm: /v1/confirm re-derives level from frozen spec + CURRENT guide, claims plan, returns execute (zero HTTP)
```

- [[wiki/concepts/dom-agent/level-rules]] — R1–R7 refusals, S1–S4 level rows, refusal codes
- [[wiki/concepts/site-profile]] — the optional operator `ui_guide` (tighten-only); partner how-to `docs/host-ui-guide.md`
- Code: `ui_agent.py:373` `evaluate_element`, `:586` `bind_step`, `:663` `action_from_ui_snapshot`, `:66` `origin_allowed` (single origin seam); `dom-snapshot.ts:225`, `dom-actions.ts:114`
- [[wiki/security/guardrails]] — invariants; [[wiki/concepts/tool-chaining]] — the reused `tool_results` loop (cap 8)

## Measurements

**pending — not yet measured.** Live measurement is deferred: ≤20 LLM calls total, free OpenRouter models, explicit user approval and a valid key required. Protocol: fresh backend, one run each of tasks C (add to cart), D (5-field shipping form), E (open product, size, add, place order), P (place order) without a guide, then P with the guide; API-baseline (`host_delegated`) C and D. Aggregate with `scripts/ui_bench.py table`. No numbers are recorded until then; "guide → fewer LLM calls" is a hypothesis, not a finding.

## Residual risks

- A misleading label on a plain JS button (`<button type="button">Add to cart</button>` that deletes) runs at **L1**; structure rules plus a guide `selector` tighten are the partner mitigation.
- DNS-rebinding window on the well-known guide fetch (admin-triggered, operator-configured URL, no redirects, 64 KiB, draft-only). Activation response shows **hashes only** — the admin must review the guide text *before* activating.
- Full-document navigation ends the loop (same-document / hash navigation only).
- The widget shadow root is `open`; hostile page JS could click Confirm. Pre-existing; the executor never clicks inside the widget and no UI step auto-confirms.
- Blocking file append in the opt-in `COPILOT_USAGE_LOG` (`observability.py:238`).
- No per-session rate limit; the step cap is request-bounded (`max_length=8`).

## Next

Planned Chrome extension reusing the framework-free `dom-snapshot.ts` / `dom-actions.ts` / `ui-agent.ts`: [[plans/open-web-extension]].
