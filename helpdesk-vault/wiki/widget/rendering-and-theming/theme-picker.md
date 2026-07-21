---
type: widget
tags: [widget, ui, theming, cookie, settings]
updated: 2026-07-21
status: current
sources: ["widget/src/styles.ts", "widget/src/theme.ts", "widget/src/size.ts", "widget/src/CopilotWidget.tsx"]
---

# Settings Menu (Theme + Size)

**TL;DR:** A gear button in the header opens a **Settings** popover with two controls, each
persisted in its own cookie: **Theme** (Slate / Aurora / Arcade) and **Size** (Small / Medium /
Large). Picking either keeps the menu open so both can be tweaked together.

- **Theme** (`theme.ts`, `copilot_theme` cookie, default `slate`): one token block per
  `data-cp-theme` in `styles.ts` — **slate** (warm paper, amber/mono, has a `prefers-color-scheme`
  dark variant), **aurora** (clean light, cyan), **arcade** (dark glass, neon cyan). Structure is
  shared; only tokens change.
- **Size** (`size.ts`, `copilot_size` cookie, default `md`): sets `data-cp-size` on `.cp-root`,
  which selects a single `--cp-scale` factor (`.9 / 1 / 1.16`). The panel width and max-height are
  `calc(… * var(--cp-scale))` and the panel base font-size is `calc(13.5px * var(--cp-scale))`;
  **all inner text is set in `em`**, so the font size follows the window size off one lever. The
  size buttons preview their scale with an "A" glyph.
- Both cookies are tiny enums (1-year, not the 4 KB-capped chat store). CSS ships as a
  `<style>{WIDGET_CSS}</style>` text child (no innerHTML → passes the XSS guard), scoped under
  `.cp-root`, so it travels into the shadow DOM. Host `data-accent` still tints the action color
  via `--copilot-accent` (theme sets the default).

Back: [[wiki/widget/rendering-and-theming]] · [[wiki/widget/embedding]]
