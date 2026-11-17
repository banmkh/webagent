"""In-memory cosine-similarity KnowledgeStore.

# TODO: persist/rehydrate embeddings (DB-backed store — later slice). The
# index is currently in-memory and rebuilt from the corpus at every startup.
"""

import numpy as np

from copilot.knowledge.chunker import Chunk, contextual_text
from copilot.knowledge.embedder import Embedder, embed_passages, embed_query


class KnowledgeStore:
    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder
        self._chunks: list[Chunk] = []
        self._matrix: np.ndarray | None = None

    def build(self, chunks: list[Chunk]) -> None:
        """Embed all chunk texts once and L2-normalize into an in-memory matrix."""
        self._chunks = list(chunks)
        if not self._chunks:
            self._matrix = np.zeros((0, 0), dtype=np.float32)
            return
        vectors = np.array(
            embed_passages(self._embedder, [contextual_text(c) for c in self._chunks]), dtype=np.float32
        )
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        self._matrix = vectors / norms

    def search(self, query: str, k: int) -> list[tuple[Chunk, float]]:
        """Return the top-K (chunk, cosine_score) pairs, highest score first."""
        if self._matrix is None or self._matrix.shape[0] == 0:
            return []
        query_vec = np.array(embed_query(self._embedder, query), dtype=np.float32)
        qnorm = np.linalg.norm(query_vec)
        if qnorm == 0:
            return []
        query_vec = query_vec / qnorm
        scores = self._matrix @ query_vec
        top_idx = np.argsort(-scores)[:k]
        return [(self._chunks[i], float(scores[i])) for i in top_idx]
