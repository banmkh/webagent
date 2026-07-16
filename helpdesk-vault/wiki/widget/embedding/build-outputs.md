---
type: widget
tags: [widget, build]
updated: 2026-07-16
status: current
sources: ["widget/package.json", "widget/vite.config.ts", "widget/vite.config.auto.ts"]
---

# Build Outputs

`package.json` build script (`widget/package.json:8`):

```
tsc -b && vite build && vite build --config vite.config.auto.ts
```

Two Vite builds run against one source tree:

- **Library build** (`widget/vite.config.ts`) — library mode, entry `src/embed.ts`, emits `dist/copilot-widget.js` (ESM) and `dist/copilot-widget.umd.cjs`. This config also holds the Vitest config (jsdom environment) — see [[wiki/ops/testing]].
- **Drop-in build** (`widget/vite.config.auto.ts`) — IIFE format, entry `src/auto.ts`, library name `Copilot` (so the bundle assigns `window.Copilot = { init }`), `fileName: 'copilot-embed'` → `dist/copilot-embed.iife.js`. It sets `emptyOutDir: false` (does not wipe the library build's output) and `inlineDynamicImports: true` (a single self-contained file).

Both configs alias `react`, `react-dom`, and the JSX runtime to `preact/compat` — the widget is authored against the React API but ships Preact. See [[wiki/history/slices]].

Bundle size + dev harnesses: [[wiki/widget/embedding/bundle-size]]. Back to [[wiki/widget/embedding]].
