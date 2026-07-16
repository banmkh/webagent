---
type: widget
tags: [widget, embedding, shadow-dom, build, security]
updated: 2026-07-16
status: current
sources: ["widget/src/auto.ts", "widget/src/auto-core.ts", "widget/src/embed.ts", "widget/src/host-context.ts", "widget/src/CopilotWidget.tsx", "widget/vite.config.ts", "widget/vite.config.auto.ts", "widget/package.json", "widget/README.md"]
---

# Widget Embedding

**TL;DR:** The widget mounts two ways — as an npm library (`mountCopilot`) or a drop-in `<script data-api-base=…>` that auto-mounts. Both converge on one mount function, isolate the UI in a Shadow DOM, guard against double-init, and capture an untrusted host context. One source tree emits two bundles; the drop-in assigns `window.Copilot`.

## Pages

- [[wiki/widget/embedding/mount-paths]] — library vs. drop-in, both via `mountCopilot`.
- [[wiki/widget/embedding/script-config]] — `readConfigFromScript` + `data-*` table.
- [[wiki/widget/embedding/auto-mount]] — double-init guard + Shadow DOM isolation.
- [[wiki/widget/embedding/host-context]] — anon id; an untrusted hint, not identity.
- [[wiki/widget/embedding/build-outputs]] — the two Vite builds + Preact aliasing.
- [[wiki/widget/embedding/bundle-size]] — ~8× size history + dev harnesses.
- [[wiki/widget/embedding/token-caveat]] — `data-service-token` needs a server proxy.

## See also

- [[wiki/widget/streaming-client]] — the `ApiClient`, SSE parsing, and reducer this widget drives
- [[wiki/widget/rendering-and-theming]] — what `CopilotWidget` renders and the XSS invariants
- [[wiki/security/sensitivity-model]] · [[wiki/architecture/http-api]] · [[wiki/ops/configuration]] · [[wiki/history/slices]]
- [[overview]]
