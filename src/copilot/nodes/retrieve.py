"""Retrieve node: pure, deterministic top-K lookup against the knowledge index.

Reads ONLY state["retrieval_query"] (a follow-up rewritten by classify to resolve pronouns)
or, absent that, state["message"] — never host_context/session_ref/user_ref/page_url. Stays
pure/deterministic: the rewrite already happened in classify, there is no LLM call here.
Abstain is decided here in code (empty results / uninitialized index) BEFORE any LLM call:
no hallucination class where the model self-judges relevance.
"""

from copilot.config import load_config
from copilot.knowledge import ABSTAIN_ANSWER, get_knowledge_index
from copilot.knowledge.chunker import display_title
from copilot.result import STATUS_ANSWERED
from copilot.state import CopilotState


def retrieve_node(state: CopilotState) -> CopilotState:
    """Look up top-K chunks for state["message"]. Sets rag_results + citations.

    An uninitialized index (e.g. fastembed missing in a non-KB deployment) is
    treated the same as an empty result set: abstain, don't crash.
    """
    query = state.get("retrieval_query") or state.get("message", "")

    try:
        index = get_knowledge_index()
        results = index.retrieve(query)
    except RuntimeError:
        results = []

    if not results:
        return {
            **state,
            "rag_results": [],
            "citations": [],
            "status": STATUS_ANSWERED,
            "answer": ABSTAIN_ANSWER,
        }

    rag_results = [
        # The page title travels with the section so the generator can tell two "Price" sections apart.
        {"source": chunk.source, "title": display_title(chunk), "score": score, "text": chunk.text}
        for chunk, score in results
    ]

    # Citations always carry source + title. The url is resolved by preference:
    #   1. the chunk's own page url (crawled/ingested corpus — document.url), else
    #   2. KB_SOURCE_BASE_URL + chunk.source (the local file-corpus convention).
    # Never fabricate a link when neither is available.
    base = load_config().source_base_url
    citations = []
    for chunk, _ in results:
        citation = {"source": chunk.source, "title": display_title(chunk)}
        chunk_url = getattr(chunk, "url", "") or ""
        if chunk_url:
            citation["url"] = chunk_url
        elif base:
            citation["url"] = base.rstrip("/") + "/" + chunk.source.lstrip("/")
        citations.append(citation)

    return {**state, "rag_results": rag_results, "citations": citations}
