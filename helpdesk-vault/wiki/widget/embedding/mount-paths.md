---
type: widget
tags: [widget, embedding, build]
updated: 2026-07-16
status: current
sources: ["widget/src/embed.ts", "widget/src/auto.ts"]
---

# The Two Mount Paths

Everything flows through one function, `mountCopilot` (`widget/src/embed.ts:16`). There are two ways to reach it.

**Path 1 — library / programmatic.** A host that already uses a bundler imports the widget and calls `mountCopilot(element, options)` directly. Options: `{ apiBase, serviceToken?, hostContext, accent?, position?, title? }`. `mountCopilot` creates an `ApiClient` bound to `window.fetch` (`createApiClient(window.fetch.bind(window), …)`), calls Preact's `createRoot(el).render(...)` to mount `CopilotWidget`, and returns an `unmount` closure. See [[wiki/widget/streaming-client]] and [[wiki/widget/rendering-and-theming]].

**Path 2 — drop-in script tag.** A host with no build step drops one `<script src="copilot-embed.iife.js" data-api-base="…">`. The auto-mount entry (`widget/src/auto.ts`) runs on load: it reads `document.currentScript` (falling back to a `script[data-api-base]` query), and if a valid config is present it auto-mounts. `auto.ts` exports only `init` (`:9`); the auto-mount is a side effect of loading (`:17`).

Config reading: [[wiki/widget/embedding/script-config]]. Back to [[wiki/widget/embedding]].
