---
type: knowledge
tags: [crawler, gates, extract]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/extract.py"]
---

# Gate 2b — content quality (post-fetch)

After fetch, `extract_main_html` (`extract.py:55`) isolates the first `<main>` / `<article>` /
`role="main"` fragment (falling back to the full body). **Main-content isolation runs first** so a
sitewide `<nav>` outside `<main>` can't sink a clean article. Then `passes_quality_gate(html, text)`
(`extract.py:95`) drops the page when:

- `len(text.strip()) < MIN_CONTENT_CHARS` (200, `extract.py:33`) → "thin content (N chars)", or
- `anchor_text_ratio > MAX_ANCHOR_RATIO` (0.6, `extract.py:37`) → "navigation shell (link ratio X)".

`anchor_text_ratio` (`extract.py:86`) is the fraction of visible text inside `<a>` tags (0.0 if
none). Extraction is regex-only (no HTML-parser dependency); `html_to_text` (`extract.py:61`) lazily
imports `html2text` (the `[crawl]` extra) with links/images ignored and `<h2>` → `##` so the heading
chunker splits naturally. A quality-gate **exception fails neutral** `(True, "")` — the page is kept.

Back to [[wiki/knowledge/crawler]].
