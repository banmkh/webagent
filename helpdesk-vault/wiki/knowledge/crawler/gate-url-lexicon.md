---
type: knowledge
tags: [crawler, gates, urlfilter]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/urlfilter.py"]
---

# Gate 1 — URL lexicon (pre-fetch, inside discovery)

`UrlFilter` (`urlfilter.py:75`) decides admission from the URL alone, so obvious junk is never
fetched:

- **`DEFAULT_EXCLUDE_PATHS`** (`urlfilter.py:34`) — 12 globs covering commerce/auth noise:
  `/cart* /checkout* /basket* /login* /logout* /signin* /signup* /register* /account* /search*
  /wishlist* /session*`. `use_default_scopes=True` applies them; user `exclude_paths` are kept
  separate (distinct skip reasons).
- **Template collapse.** `is_id_segment` (`urlfilter.py:50`) flags a segment as an id when it is
  all-digit, a UUID, `>= 16` hex chars, or "opaque" (length `>= 8` **and** digit density `>= 0.3` —
  keeping human slugs like `top-10-games`). `template_of` (`urlfilter.py:68`) replaces id segments
  with `{id}` and drops the query string; at most `max_per_template` URLs (default 3, floored `>= 1`)
  per template are admitted, so a thousand-page catalog contributes only a handful of samples.
- **`allow`** (`urlfilter.py:94`) order: default scope → user exclude → include miss → template over
  cap (the template check fires only when the collapsed template differs from the raw path).
  `skip_summary` (`urlfilter.py:114`) reports up to 20 samples plus a `(+N more)` count.

Back to [[wiki/knowledge/crawler]].
