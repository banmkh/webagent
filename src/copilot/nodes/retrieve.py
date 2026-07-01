"""Retrieve node: pure, deterministic top-K lookup against the knowledge index.

Reads ONLY state["message"] — never host_context/session_ref/user_ref/page_url.
Abstain is decided here in code (empty results / uninitialized index) BEFORE
any LLM call: no hallucination class where the model self-judges relevance.
"""

from copilot.config import load_config
from copilot.knowledge import ABSTAIN_ANSWER, get_knowledge_index
from copilot.result import STATUS_ANSWERED
from copilot.state import CopilotState


def retrieve_node(state: CopilotState) -> CopilotState:
    """Look up top-K chunks for state["message"]. Sets rag_results + citations.

    An uninitialized index (e.g. fastembed missing in a non-KB deployment) is
    treated the same as an empty result set: abstain, don't crash.
    """
    message = state.get("message", "")

    try:
        index = get_knowledge_index()
        results = index.retrieve(message)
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
        {"source": chunk.source, "title": chunk.title, "score": score, "text": chunk.text}
        for chunk, score in results
    ]

    # Citations always carry source + title. A resolvable url is added ONLY when
    # KB_SOURCE_BASE_URL is configured — never fabricate a link for a local corpus.
    base = load_config().source_base_url
    citations = []
    for chunk, _ in results:
        citation = {"source": chunk.source, "title": chunk.title}
        if base:
            citation["url"] = base.rstrip("/") + "/" + chunk.source.lstrip("/")
        citations.append(citation)

    return {**state, "rag_results": rag_results, "citations": citations}
