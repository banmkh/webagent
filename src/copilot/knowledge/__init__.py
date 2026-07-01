"""Knowledge base + RAG: corpus loading, chunking, embedding, retrieval.

Importing this package must never require `fastembed` (an optional extra) —
FastEmbedEmbedder imports it lazily inside its constructor.
"""

from copilot.knowledge.chunker import Chunk
from copilot.knowledge.embedder import Embedder, FastEmbedEmbedder
from copilot.knowledge.index import (
    get_knowledge_index,
    init_knowledge_index,
    reset_knowledge_index,
)
from copilot.knowledge.retriever import Retriever
from copilot.knowledge.store import KnowledgeStore

# Fixed abstain answer: returned as-is when retrieval finds nothing above
# min_score, or when the generate LLM emits the <ABSTAIN> sentinel. Defined
# once here so both nodes and tests share the exact same string.
ABSTAIN_ANSWER = (
    "I don't have enough information in the knowledge base to answer that. "
    "Please contact support for help."
)

__all__ = [
    "ABSTAIN_ANSWER",
    "Chunk",
    "Embedder",
    "FastEmbedEmbedder",
    "KnowledgeStore",
    "Retriever",
    "init_knowledge_index",
    "get_knowledge_index",
    "reset_knowledge_index",
]
