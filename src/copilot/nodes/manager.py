"""Manager node: deterministic routing after evaluate_node scores the answer.

No LLM call. Reads only state["eval"] + state["eval_attempts"]; every score is
parsed defensively so a malformed or adversarial critic verdict can never
pass the threshold by omission or type confusion — missing/wrong-typed/
out-of-range keys default to the FAIL value, never pass (plan decision 4).

Decisions:
  send       — scores above threshold; pass through to respond.
  regenerate — below threshold AND attempts < eval_max_attempts; increment
               the counter here (never recomputed from critic output, which
               the critic could manipulate) so the loop is provably bounded.
  abstain    — below threshold AND attempts exhausted; status=answered with
               ABSTAIN_ANSWER, per TASK.md (not needs_clarification).
"""

import logging

from copilot.config import load_config
from copilot.knowledge import ABSTAIN_ANSWER
from copilot.result import STATUS_ANSWERED
from copilot.state import CopilotState

logger = logging.getLogger(__name__)

_SCORE_MIN = 1
_SCORE_MAX = 5


def _clamp_int(value: object) -> int:
    """Coerce a critic score to int; non-int or out-of-[1,5] → 0 (FAIL)."""
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    if value < _SCORE_MIN or value > _SCORE_MAX:
        return 0
    return value


def manager_node(state: CopilotState) -> CopilotState:
    """Decide send / regenerate / abstain based on the critic verdict."""
    cfg = load_config()
    ev = state.get("eval", {})
    if not isinstance(ev, dict):
        # Defensive: evaluate_node already guarantees a dict verdict, but never
        # call .get() on a non-dict — a malformed verdict defaults to FAIL, not a crash.
        ev = {}
    attempts = state.get("eval_attempts", 0)
    correlation_id = state.get("correlation_id", "")

    answerable = bool(ev.get("answerable", False))
    groundedness = _clamp_int(ev.get("groundedness"))
    relevance = _clamp_int(ev.get("relevance"))

    above = answerable and groundedness >= cfg.eval_min and relevance >= cfg.eval_min

    if above:
        decision = "send"
        new_state = {**state, "eval_decision": decision}
    elif attempts < cfg.eval_max_attempts:
        decision = "regenerate"
        new_state = {**state, "eval_decision": decision, "eval_attempts": attempts + 1}
    else:
        decision = "abstain"
        new_state = {
            **state,
            "eval_decision": decision,
            "status": STATUS_ANSWERED,
            "answer": ABSTAIN_ANSWER,
            "citations": [],
        }

    logger.info(
        "eval_decision decision=%s answerable=%s groundedness=%s relevance=%s "
        "attempts=%s correlation_id=%s",
        decision, answerable, groundedness, relevance, attempts, correlation_id,
    )
    return new_state
