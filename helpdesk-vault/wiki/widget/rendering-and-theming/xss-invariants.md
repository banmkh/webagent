---
type: widget
tags: [widget, xss, security]
updated: 2026-07-16
status: current
sources: ["widget/src/markdown.tsx", "widget/src/CopilotWidget.tsx"]
---

# XSS and Behavior Invariants

The full invariant set enforced by this module (and asserted by the test suite in [[wiki/ops/testing]]):

1. **No HTML injection anywhere** — no `dangerouslySetInnerHTML`, no `innerHTML`. A static test asserts these strings never appear in source.
2. **No `<img>` from model content** — blocks `onerror`-based exfiltration.
3. **URL allowlist** — `http`/`https` only, everywhere a link can appear.
4. **Color allowlist** — validated, applied via `setProperty` only.
5. **Shadow DOM isolation** — see [[wiki/widget/embedding]].
6. **No auto-send / no auto-confirm** — mounting the widget never issues a request; confirming/verifying is always an explicit user action. The client holds **no** action registry (`ai-actions.json` is not consumed client-side); all gating is server-driven via the `AgentResult.plan` and `/v1/confirm`.

These invariants and their server-side counterparts are catalogued in [[wiki/security/guardrails]]. Back to [[wiki/widget/rendering-and-theming]].
