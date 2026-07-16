---
type: widget
tags: [widget, markdown, xss, security]
updated: 2026-07-16
status: current
sources: ["widget/src/markdown.tsx"]
---

# The Markdown Renderer

`Markdown({ text })` (`widget/src/markdown.tsx:77`) runs the `marked` **lexer** and walks the resulting token tree into JSX via `renderTokens` — it never uses `marked`'s HTML output and never sets `innerHTML`. This is the core XSS defense, working with `url.ts`.

`renderToken` (`widget/src/markdown.tsx:23`) handles token types:

- `space` → `null`
- `heading` → `h1`–`h6`, clamped to the valid range
- `paragraph`; `list` → `ol`/`ul` with `li` children; `code` → `pre > code`
- `strong` / `em` / `codespan` / `text`
- `link` → an anchor **only when** `safeHref` is non-null (otherwise children render bare), `target="_blank" rel="noopener noreferrer"`
- `image` → **ALT TEXT ONLY** — never an `<img>` element

Any default/unknown token type, **including `html`**, routes to `renderRaw` (`:11`), which renders `token.raw` as a JSX text child. Because JSX auto-escapes text children, raw HTML appears as **literal escaped text** — never parsed as markup. Blocking `<img>` closes the classic `<img src=x onerror=…>` exfiltration vector.

Allowlists: [[wiki/widget/rendering-and-theming/url-and-color-allowlists]]. Back to [[wiki/widget/rendering-and-theming]].
