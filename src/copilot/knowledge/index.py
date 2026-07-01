"""Module-level KnowledgeIndex (Retriever) singleton.

Mirrors the init_shared_adapter/get_shared_adapter pattern in actions.py: the
app lifespan calls init_knowledge_index() once at startup; the retrieve node
calls get_knowledge_index() per request. Nodes are plain `async def(state)`
and cannot take constructor deps, so a process-wide singleton is the pattern
consistent with the rest of this codebase. Tests inject a fake embedder and
call reset_knowledge_index() in teardown.
"""

from copilot.config import Config
from copilot.knowledge.embedder import Embedder, FastEmbedEmbedder
from copilot.knowledge.loader import load_corpus
from copilot.knowledge.retriever import Retriever
from copilot.knowledge.store import KnowledgeStore

_INDEX: Retriever | None = None


def init_knowledge_index(cfg: Config, embedder: Embedder | None = None) -> None:
    """Build the knowledge index from cfg.knowledge_dir. Called by app lifespan.

    Raises whatever the embedder constructor raises (e.g. missing fastembed).
    The caller wraps this in try/except so a missing optional dependency
    degrades gracefully instead of crashing the app.
    """
    global _INDEX
    active_embedder = embedder if embedder is not None else FastEmbedEmbedder(cfg.embed_model)
    chunks = load_corpus(cfg.knowledge_dir)
    store = KnowledgeStore(active_embedder)
    store.build(chunks)
    _INDEX = Retriever(store, cfg.kb_top_k, cfg.kb_min_score)


def get_knowledge_index() -> Retriever:
    """Return the singleton Retriever. Raises RuntimeError if uninitialized."""
    if _INDEX is None:
        raise RuntimeError("Knowledge index is not initialized")
    return _INDEX


def reset_knowledge_index() -> None:
    """Test helper: clear the singleton so tests don't leak state across runs."""
    global _INDEX
    _INDEX = None
