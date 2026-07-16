---
type: knowledge
tags: [crawler, gates, embeddings]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/knowledge_score.py"]
---

# Gate 2c — knowledge centroid (post-fetch, zero API cost)

`KnowledgeClassifier` (`knowledge_score.py:64`) is an embedding-centroid "is this help content?"
classifier that reuses the crawl `Embedder` and makes **no network call**. At construction it
embeds and mean-pools two prototype sets **once**:

- `PROTOTYPES_KEEP` — FAQ/answers, help-center troubleshooting, product docs/how-to,
  ToS/policies/support.
- `PROTOTYPES_DROP` — catalog listing, product detail (price + buy), cart/checkout, login/account.

`score(title, text)` (`knowledge_score.py:73`) embeds a probe of `title + text[:500]`
(`_PROBE_CHARS`) and returns `cos(probe, keep) - cos(probe, drop)`. `is_knowledge`
(`knowledge_score.py:79`) keeps the page when `score >= -margin` (default 0.05) — i.e. it only
drops pages that lean *clearly* catalog-side, keeping borderline pages. The classifier is
deliberately pure-Python (the crawl layer stays numpy-free and unit-testable with a fake
`Embedder`). A knowledge-gate **exception fails neutral** `(True, 0.0)`.

Back to [[wiki/knowledge/crawler]].
