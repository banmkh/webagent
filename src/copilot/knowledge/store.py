"""In-memory cosine-similarity KnowledgeStore, with a diacritic-aware lexical fallback.

# TODO: persist/rehydrate embeddings (DB-backed store — later slice). The
# index is currently in-memory and rebuilt from the corpus at every startup.

Vietnamese typed without diacritics ("phi ship noi thanh") is the one query class every dense
model tested fails on (Hit@4 0.40–0.55, rag bench 2026-11-18). For exactly those queries — ASCII
only, yet matching the corpus vocabulary once the corpus is diacritic-folded — a BM25 ranking
over folded tokens is fused in with reciprocal-rank fusion. Applying BM25 to EVERY query hurt
English and paraphrased questions, hence the routing: e5-small Hit@4 0.870 -> 0.930.
"""

import math
import re
from collections import Counter

import numpy as np

from copilot.knowledge.chunker import Chunk, contextual_text, fold_diacritics
from copilot.knowledge.embedder import Embedder, embed_passages, embed_query

_WORD = re.compile(r"[0-9a-z\u00c0-\u1ef9]+")
_RRF_K = 60  # the standard reciprocal-rank-fusion constant
_FUSE_DEPTH = 50


def _tokens(text: str, folded: bool) -> list[str]:
    text = text.lower()
    return _WORD.findall(fold_diacritics(text) if folded else text)


class _Bm25:
    """Okapi BM25 over pre-tokenized documents (k1=1.5, b=0.75)."""

    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self._tf = [Counter(d) for d in docs]
        self._len = np.array([len(d) for d in docs], dtype=np.float32)
        self._avg = float(self._len.mean()) if len(docs) else 0.0
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self._k1, self._b = k1, b

    def scores(self, query: list[str]) -> np.ndarray:
        out = np.zeros(len(self._tf), dtype=np.float32)
        norm = self._k1 * (1 - self._b + self._b * self._len / (self._avg or 1.0))
        for term in set(query):
            idf = self._idf.get(term)
            if idf is None:
                continue
            tf = np.array([d.get(term, 0) for d in self._tf], dtype=np.float32)
            out += idf * tf * (self._k1 + 1) / (tf + norm)
        return out


class KnowledgeStore:
    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder
        self._chunks: list[Chunk] = []
        self._matrix: np.ndarray | None = None
        self._bm25: _Bm25 | None = None
        self._raw_vocab: set[str] = set()
        self._folded_vocab: set[str] = set()

    def build(self, chunks: list[Chunk]) -> None:
        """Embed all chunk texts once and L2-normalize into an in-memory matrix."""
        self._chunks = list(chunks)
        if not self._chunks:
            self._matrix = np.zeros((0, 0), dtype=np.float32)
            self._bm25 = None
            return
        texts = [contextual_text(c) for c in self._chunks]
        vectors = np.array(embed_passages(self._embedder, texts), dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        self._matrix = vectors / norms
        folded_docs = [_tokens(t, folded=True) for t in texts]
        self._bm25 = _Bm25(folded_docs)
        self._folded_vocab = {t for d in folded_docs for t in d}
        self._raw_vocab = {w for text in texts for w in _tokens(text, folded=False)}

    def is_unaccented_vietnamese(self, query: str) -> bool:
        """ASCII query whose words mostly exist in the folded corpus, at least one ONLY when folded.

        English questions are ASCII too but rarely hit the folded Vietnamese vocabulary; a
        Vietnamese query typed with its accents is not ASCII.
        """
        if not query.isascii():
            return False
        words = _tokens(query, folded=False)
        if not words:
            return False
        in_folded = sum(w in self._folded_vocab for w in words)
        only_folded = sum(w in self._folded_vocab and w not in self._raw_vocab for w in words)
        return in_folded / len(words) >= 0.6 and only_folded >= 1

    def search(self, query: str, k: int) -> list[tuple[Chunk, float]]:
        """Return the top-K (chunk, cosine_score) pairs, best first.

        Scores stay cosine similarities even when the lexical ranking re-orders the list, so the
        KB_MIN_SCORE floor keeps one meaning.
        """
        if self._matrix is None or self._matrix.shape[0] == 0:
            return []
        query_vec = np.array(embed_query(self._embedder, query), dtype=np.float32)
        qnorm = np.linalg.norm(query_vec)
        if qnorm == 0:
            return []
        query_vec = query_vec / qnorm
        scores = self._matrix @ query_vec
        order = list(np.argsort(-scores))
        if self._bm25 is not None and self.is_unaccented_vietnamese(query):
            lex = self._bm25.scores(_tokens(query, folded=True))
            lexical = [i for i in np.argsort(-lex) if lex[i] > 0]  # no term match = no lexical vote
            fused: dict[int, float] = {}
            for ranking in (order[:_FUSE_DEPTH], lexical[:_FUSE_DEPTH]):
                for rank, i in enumerate(ranking):
                    fused[int(i)] = fused.get(int(i), 0.0) + 1.0 / (_RRF_K + rank + 1)
            order = sorted(fused, key=lambda i: -fused[i])
        return [(self._chunks[i], float(scores[i])) for i in order[:k]]
