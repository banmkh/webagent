"""Generate node: strict extractive QA over the chunks retrieve_node found.

Reads ONLY state["message"] and rag_results text — never host_context. The
LLM call carries no action catalog and no tool/function schema: even a
malicious corpus chunk has nothing to invoke.

On a regenerate pass (eval_attempts > 0), a sanitized critic reason is
appended as a labeled system note — never concatenated into the user text —
so the critic's (untrusted) text can only steer tone, not act as an
instruction injected as if from the user.
"""

import logging
import re

from copilot import llm
from copilot.knowledge import ABSTAIN_ANSWER
from copilot.result import STATUS_ANSWERED
from copilot.state import CopilotState

logger = logging.getLogger(__name__)

_ABSTAIN_SENTINEL = "<ABSTAIN>"
_MAX_REASON_LEN = 300

_SYSTEM_PROMPT = (
    "You are a support assistant. Answer the user's question using ONLY the "
    "information in the CONTEXT block below. Do not use outside knowledge. "
    f"If the CONTEXT does not contain the answer, respond with exactly: {_ABSTAIN_SENTINEL}"
)


def _sanitize_reason(reason: str) -> str:
    """Strip control chars and clamp length before a critic reason reaches a prompt."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", reason)
    return cleaned[:_MAX_REASON_LEN]


def _build_messages(
    message: str, rag_results: list[dict], repair_reason: str = ""
) -> list[dict[str, str]]:
    context_block = "\n\n".join(
        f"[{r['title']}]\n{r['text']}" for r in rag_results
    )
    user_content = f"CONTEXT:\n{context_block}\n\nQUESTION:\n{message}"
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]
    if repair_reason:
        note = (
            "A prior attempt was rejected by review: "
            f"{_sanitize_reason(repair_reason)}. Ground every claim strictly in CONTEXT."
        )
        messages.append({"role": "system", "content": note})
    return messages


async def generate_node(state: CopilotState) -> CopilotState:
    """Generate a grounded answer from rag_results, or abstain."""
    message = state.get("message", "")
    rag_results = state.get("rag_results", [])
    citations = state.get("citations", [])

    repair_reason = ""
    if state.get("eval_attempts", 0) > 0:
        reason = state.get("eval", {}).get("reason", "")
        if isinstance(reason, str):
            repair_reason = reason

    messages = _build_messages(message, rag_results, repair_reason)
    try:
        raw = await llm.chat_completion(messages, temperature=0.0)
    except Exception as exc:
        # Log the exception TYPE only (never the message: it may embed CONTEXT/
        # prompt text or key fragments). Abstaining silently once hid a hard 402.
        logger.warning(
            "generate LLM call failed (%s); abstaining", type(exc).__name__
        )
        return {
            **state,
            "status": STATUS_ANSWERED,
            "answer": ABSTAIN_ANSWER,
            "citations": [],
        }

    answer = raw.strip()
    if answer == _ABSTAIN_SENTINEL or not answer:
        return {
            **state,
            "status": STATUS_ANSWERED,
            "answer": ABSTAIN_ANSWER,
            "citations": [],
        }

    return {**state, "status": STATUS_ANSWERED, "answer": answer, "citations": citations}
