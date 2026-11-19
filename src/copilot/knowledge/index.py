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

    KB_BACKEND picks the corpus: `pg` = pgvector over the crawled DB (dense only), `memory` =
    the in-memory index built from cfg.knowledge_dir (page headers + routed BM25 — the
    measured Vietnamese setup), `auto` (default) = pg iff DATABASE_URL is set. `memory` lets a
    deployment keep plans/tokens in Postgres while retrieval stays hybrid. Raises whatever the embedder constructor raises (e.g. missing
    fastembed); the caller wraps this in try/except so a missing optional dependency
    degrades gracefully instead of crashing the app.
    """
    global _INDEX
    active_embedder = embedder if embedder is not None else FastEmbedEmbedder(cfg.embed_model)
    use_pg = cfg.kb_backend == "pg" or (cfg.kb_backend == "auto" and bool(cfg.database_url))
    if use_pg:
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
