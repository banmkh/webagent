---
type: widget
tags: [widget, build]
updated: 2026-07-16
status: current
sources: ["widget/package.json", "widget/README.md"]
---

# Bundle-size History & Dev Harnesses

**Bundle-size history:**

| Milestone | Raw | Gzip |
|-----------|-----|------|
| React 19 baseline | 593.97 kB | 180.10 kB |
| Preact + marked | 70.21 kB | 23.69 kB |
| + SSE + theming | 74.34 kB | 25.10 kB |

The React→Preact swap plus a hand-rolled markdown renderer (`marked` lexer, no React) cut the bundle roughly 8× — the decisive move for a widget meant to load on arbitrary host pages.

**Dev harnesses.** `npm run dev` serves `index.html` against a backend at `localhost:8000`. `embed-demo.html` is a bundler-free demo that exercises the drop-in path directly. See [[wiki/ops/docker-and-ci]] for the backend side of local dev.

Build configs: [[wiki/widget/embedding/build-outputs]]. Back to [[wiki/widget/embedding]].
