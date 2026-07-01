"""Retriever: top-K search filtered by a minimum similarity score."""

from copilot.knowledge.chunker import Chunk
from copilot.knowledge.store import KnowledgeStore


class Retriever:
    def __init__(self, store: KnowledgeStore, top_k: int, min_score: float) -> None:
        self._store = store
        self._top_k = top_k
        self._min_score = min_score

    def retrieve(self, query: str) -> list[tuple[Chunk, float]]:
        results = self._store.search(query, self._top_k)
        return [(chunk, score) for chunk, score in results if score >= self._min_score]
