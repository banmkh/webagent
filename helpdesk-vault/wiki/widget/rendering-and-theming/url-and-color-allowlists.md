---
type: widget
tags: [widget, theming, xss, security]
updated: 2026-07-16
status: current
sources: ["widget/src/url.ts", "widget/src/color.ts"]
---

# URL and Color Allowlists

`safeHref` (`widget/src/url.ts:1`) parses with `new URL(...)`; it returns the normalized string **only** for `http:` / `https:` schemes. `javascript:`, `data:`, and unparseable inputs return `null`. Every anchor in both the markdown renderer and citations gates on this.

`safeColor` (`widget/src/color.ts:8`) accepts a hex color (`#rgb` / `#rrggbb` / `#rrggbbaa`), a named color (`[a-zA-Z]{3,20}`), or a functional color (`rgb()` / `rgba()` / `hsl()` / `hsla()`) whose contents match a `[\d.%,\s]` charset; anything else returns `null`. This blocks `url(...)` payloads and CSS breakouts. The validated value is applied **only** via `style.setProperty('--copilot-accent', …)` — never string-interpolated into a stylesheet.

Host-supplied `data-accent`, `data-position`, and `data-title` (from [[wiki/widget/embedding]]) flow through these guards: accent through `safeColor`, and the title is escaped as normal JSX text.

Back to [[wiki/widget/rendering-and-theming]].
