"""Module-level KnowledgeIndex (Retriever) singleton.

Mirrors the init_shared_adapter/get_shared_adapter pattern in actions.py: the
app lifespan calls init_knowledge_index() once at startup; the retrieve node
calls get_knowledge_index() per request. Nodes are plain `async def(state)`
and cannot take constructor deps, so a process-wide singleton is the pattern
consistent with the rest of this codebase. Tests inject a fake embedder and
call reset_knowledge_index() in teardown.
"""

from typing import Any, Protocol

from copilot.config import Config
from copilot.knowledge.chunker import Chunk
from copilot.knowledge.embedder import Embedder, FastEmbedEmbedder
from copilot.knowledge.loader import load_corpus
from copilot.knowledge.retriever import Retriever
from copilot.knowledge.store import KnowledgeStore


class KnowledgeIndex(Protocol):
    """The `.retrieve()` contract shared by the in-memory Retriever and PgKnowledgeIndex."""

    def retrieve(self, query: str) -> list[tuple[Chunk, float]]:
        ...


_INDEX: KnowledgeIndex | None = None


def init_knowledge_index(cfg: Config, embedder: Embedder | None = None) -> None:
    """Build the knowledge index. Called by app lifespan.

    When cfg.database_url is set, back retrieval with pgvector (corpus lives in the
    crawled DB, not a local directory). Otherwise build the in-memory index from
    cfg.knowledge_dir. Raises whatever the embedder constructor raises (e.g. missing
    fastembed); the caller wraps this in try/except so a missing optional dependency
    degrades gracefully instead of crashing the app.
    """
    global _INDEX
    active_embedder = embedder if embedder is not None else FastEmbedEmbedder(cfg.embed_model)
    if cfg.database_url:
        from copilot.knowledge.pg_index import PgKnowledgeIndex

        _INDEX = PgKnowledgeIndex(
            cfg.database_url,
            active_embedder,
            cfg.kb_top_k,
            cfg.kb_min_score,
            site_domain=cfg.kb_site_domain,
        )
        return
    chunks = load_corpus(cfg.knowledge_dir)
    store = KnowledgeStore(active_embedder)
    store.build(chunks)
    _INDEX = Retriever(store, cfg.kb_top_k, cfg.kb_min_score)


def get_knowledge_index() -> Any:
    """Return the singleton knowledge index. Raises RuntimeError if uninitialized."""
    if _INDEX is None:
        raise RuntimeError("Knowledge index is not initialized")
    return _INDEX


def reset_knowledge_index() -> None:
    """Test helper: clear the singleton so tests don't leak state across runs."""
    global _INDEX
    _INDEX = None
