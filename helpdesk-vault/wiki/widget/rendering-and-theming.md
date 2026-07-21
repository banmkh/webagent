---
type: widget
tags: [widget, rendering, markdown, theming, xss, security]
updated: 2026-07-16
status: current
sources: ["widget/src/CopilotWidget.tsx", "widget/src/messages.tsx", "widget/src/markdown.tsx", "widget/src/url.ts", "widget/src/color.ts"]
---

# Rendering & Theming

**TL;DR:** `CopilotWidget` renders one view per `AgentResult` status, but only the most recent turn is interactive. Model text goes through a hand-rolled markdown renderer that walks the `marked` lexer into JSX, renders raw HTML as escaped literal text, never emits `<img>`, and allowlists link URLs. Theming is a single validated accent color set via a CSS custom property. Together these enforce a hard set of XSS invariants.

## Pages

- [[wiki/widget/rendering-and-theming/copilot-widget]] — root component, handlers, a11y.
- [[wiki/widget/rendering-and-theming/theme-picker]] — Settings menu (gear): Slate/Aurora/Arcade themes + Small/Medium/Large size (font follows window via `--cp-scale`), each cookie-persisted.
- [[wiki/widget/rendering-and-theming/per-status-rendering]] — `AgentResultView` forms.
- [[wiki/widget/rendering-and-theming/executed-rendering]] — the `ResultData` renderer.
- [[wiki/widget/rendering-and-theming/live-vs-non-live]] — only the latest prompt is live.
- [[wiki/widget/rendering-and-theming/citations]] — `CitationLink` + `dedupeCitations`.
- [[wiki/widget/rendering-and-theming/markdown-renderer]] — lexer-to-JSX, no `innerHTML`.
- [[wiki/widget/rendering-and-theming/url-and-color-allowlists]] — `safeHref`, `safeColor`.
- [[wiki/widget/rendering-and-theming/xss-invariants]] — the six-point catalogue.

## See also

- [[wiki/widget/streaming-client]] — the `AgentResult` union and reducer feeding these views
- [[wiki/widget/embedding]] — Shadow DOM, accent/title config, no-auto-send
- [[wiki/security/guardrails]] · [[wiki/security/sensitivity-model]] · [[wiki/concepts/abstain-and-critic]]
- [[overview]]
