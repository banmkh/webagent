---
type: widget
tags: [widget, ui, theming, cookie]
updated: 2026-07-16
status: current
sources: ["widget/src/styles.ts", "widget/src/theme.ts", "widget/src/CopilotWidget.tsx"]
---

# Theme Picker (Slate / Aurora / Arcade)

**TL;DR:** The widget UI was redesigned from bare inline styles (bold-text user, plain-text bot,
raw textarea) into a real chat surface — sender bubbles + avatar, header identity with a status
dot, styled action cards, citation chips, a composer with a send icon, and empty-state
suggestion chips. Users pick one of three **themes**, persisted in a cookie (default `slate`).

- Themes (`styles.ts`, one token block per `data-cp-theme`): **slate** (warm paper, amber/mono,
  has a `prefers-color-scheme` dark variant), **aurora** (clean light, cyan), **arcade** (dark
  glass, neon cyan). Structure is shared; only tokens change.
- Persistence (`theme.ts`): `copilot_theme` cookie (1-year, tiny enum — not the 4 KB-capped chat
  store), read on mount, written on pick. A gear in the header opens the picker.
- CSS ships as a `<style>{WIDGET_CSS}</style>` text child (no innerHTML → passes the XSS guard),
  scoped under `.cp-root`, so it travels into the shadow DOM. Host `data-accent` still tints the
  action color via `--copilot-accent` (theme sets the default).

Back: [[wiki/widget/rendering-and-theming]] · [[wiki/widget/embedding]]
