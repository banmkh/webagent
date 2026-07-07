"""Embedding-centroid "is this help content?" classifier — zero API/LLM cost.

Reuses the `Embedder` already passed into `crawl_site`: a small set of KEEP and
DROP prototype sentences are embedded ONCE and mean-pooled into two centroids.
A page is scored by `cos(probe, keep) - cos(probe, drop)`; it is dropped only when
that score falls clearly below zero (`< -margin`), so borderline pages are KEPT.
Conservative by design — the gate narrows a crawl toward documentation/support
content, it never re-admits anything Layer 1 dropped, and it makes no network call.
"""

from __future__ import annotations

import math

from copilot.knowledge.embedder import Embedder

PROTOTYPES_KEEP = (
    "frequently asked questions and answers",
    "help center troubleshooting guide",
    "product documentation and how-to instructions",
    "terms of service, policies, and support information",
)
PROTOTYPES_DROP = (
    "product catalog listing page",
    "individual product detail page with price and buy button",
    "shopping cart and checkout page",
    "login and account management page",
)

# Only the first ~500 chars of body are probed: the lead of a page is the most
# reliable signal of its kind, and a single short probe keeps this to one embed call.
_PROBE_CHARS = 500


# These are deliberately pure-Python (not the numpy-vectorized cosine in
# knowledge/store.py): the crawl layer stays numpy-free, and the classifier is then
# trivially unit-testable with any Embedder returning plain float lists (the offline
# FakeEmbedder), with no ML-runtime dependency pulled into the crawl path.
def _mean_pool(vectors: list[list[float]]) -> list[float]:
    """Element-wise mean of equal-length vectors."""
    if not vectors:
        return []
    dim = len(vectors[0])
    out = [0.0] * dim
    for vec in vectors:
        for i in range(dim):
            out[i] += vec[i]
    n = float(len(vectors))
    return [v / n for v in out]


def _cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two vectors; 0.0 if either is empty or zero-norm."""
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class KnowledgeClassifier:
    """Keep/drop centroid classifier. Prototypes are embedded once at construction."""

    def __init__(self, embedder: Embedder, margin: float = 0.05) -> None:
        self._embedder = embedder
        self._margin = margin
        self._keep = _mean_pool(embedder.embed(list(PROTOTYPES_KEEP)))
        self._drop = _mean_pool(embedder.embed(list(PROTOTYPES_DROP)))

    def score(self, title: str, text: str) -> float:
        """cos(probe, keep) - cos(probe, drop); >0 leans knowledge, <0 leans catalog."""
        probe_text = f"{title}\n{text[:_PROBE_CHARS]}".strip()
        probe = self._embedder.embed([probe_text])[0]
        return _cosine(probe, self._keep) - _cosine(probe, self._drop)

    def is_knowledge(self, title: str, text: str) -> tuple[bool, float]:
        """(keep, score). Drops ONLY when the page is clearly catalog-side (< -margin)."""
        s = self.score(title, text)
        return (s >= -self._margin, s)
