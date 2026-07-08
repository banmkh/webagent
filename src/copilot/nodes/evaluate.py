"""Evaluate node: critic LLM call that scores the generate_node answer.

Reads ONLY state["message"], state["rag_results"], and state["answer"] — never
host_context. The critic prompt carries no action catalog and no tool/function
schema: it only judges an already-generated answer, so even a malicious
corpus chunk or a manipulated verdict has nothing to invoke.

Fail-open on ANY parse/infra error: retrieve_node's deterministic min_score
floor already gates before generation, so the critic is a second opinion, not
the only gate (see plan decision 3). The audit log line distinguishes
"critic infra/parse failure" from "critic said pass" so fail-opens can be
alarmed operationally.
"""

import logging

from copilot import llm
from copilot.config import load_config
from copilot.jsonutil import extract_json
from copilot.state import CopilotState

logger = logging.getLogger(__name__)

_FAIL_OPEN_VERDICT: dict = {
    "answerable": True,
    "groundedness": 5,
    "relevance": 5,
    "reason": "critic_error_fail_open",
}

_SYSTEM_PROMPT = (
    "You are a strict quality critic for a support co-pilot. Given the user "
    "question, the evidence snippets, and a candidate answer, evaluate the "
    "answer and respond ONLY with valid JSON in exactly this shape:\n"
    '{"answerable": <bool>, "groundedness": <1-5>, "relevance": <1-5>, "reason": "<short>"}\n'
    "Definitions:\n"
    "  answerable: true if the evidence contains enough information to answer the question.\n"
    "  groundedness: 1=not grounded (invented facts), 5=fully grounded in the evidence.\n"
    "  relevance: 1=irrelevant to the question, 5=directly answers the question.\n"
    "  reason: one short sentence explaining the scores.\n"
    "Do not include any other text."
)


def _build_messages(message: str, rag_results: list[dict], answer: str) -> list[dict[str, str]]:
    context_block = "\n\n".join(f"[{r['title']}]\n{r['text']}" for r in rag_results)
    user_content = (
        f"QUESTION:\n{message}\n\nEVIDENCE:\n{context_block}\n\nCANDIDATE ANSWER:\n{answer}"
    )
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


async def evaluate_node(state: CopilotState) -> CopilotState:
    """Critic: score the generated answer against the question and evidence."""
    cfg = load_config()
    message = state.get("message", "")
    answer = state.get("answer", "")
    rag_results = state.get("rag_results", [])
    correlation_id = state.get("correlation_id", "")

    messages = _build_messages(message, rag_results, answer)
    try:
        # max_tokens deliberately NOT pinned low: the verdict JSON is small, but
        # verbose critics (long "reason" sentences, reasoning-model routes) blew
        # through a hardcoded 120 and truncated mid-string → constant fail-open.
        # The env-tunable default (COPILOT_MAX_TOKENS) gives ample headroom.
        raw = await llm.chat_completion(
            messages, temperature=0.0, model=cfg.eval_model or None
        )
        # extract_json enforces a JSON object; a non-dict verdict raises here and
        # is caught below → fail-open (a malformed critic must not crash the graph).
        verdict = extract_json(raw)
    except Exception as exc:
        # Exception TYPE only (never the message: it may embed evidence/prompt
        # text or key fragments). Distinguishes an infra/parse fail-open from a
        # genuine critic pass so fail-opens can be alarmed operationally.
        logger.warning(
            "eval_error reason=critic_parse_or_infra_error (%s) correlation_id=%s",
            type(exc).__name__, correlation_id,
        )
        return {**state, "eval": _FAIL_OPEN_VERDICT}

    return {**state, "eval": verdict}
