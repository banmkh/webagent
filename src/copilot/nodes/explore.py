"""Keep going when a page does not answer a question (extension, Page Model v2 only).

On the WebVoyager sample (2026-12-03) 14 of 46 failures ended on "I couldn't find that on this page"
or on half an answer while the rest was one or two links away. When the page answer abstains or is
marked partial, the request goes back to classify ONCE, asking for a single step toward the missing
part. What the page did answer travels with that step (``found``) and is evidence on the next page.

Limits: never for a question about this very page or a selection; at most EXPLORE_MAX such moves per
user turn, inside the normal step cap; only an L1 page step, or typing search words the user did not
write (L2, so the card shows them first). Anything else (no step, a refusal, another L2/L3 step)
returns the answer there was.
"""

from __future__ import annotations

import re

from copilot import ui_agent
from copilot.chain import FOUND_MAX_CHARS
from copilot.config import load_config
from copilot.result import STATUS_ANSWERED
from copilot.state import CopilotState

EXPLORE_MAX = 4

EXPLORE_HINT = (
    "you planned to answer from the page shown now, but it was read and it does not contain (all of) the answer. "
    "Do not plan \"question\" or \"done\" again. Answer category \"action\" with the ONE step on this site most likely "
    "to lead to the missing information: the link, menu item or tab whose name fits it best (a section, standings, "
    "details, specifications, help, FAQ, support; also in the header or footer), an item of the list shown, \"show "
    "more\", or the site's search box with a few words of the request. Do not go back to a page already visited. Only "
    "if nothing here can lead to it, answer \"question\""
)

# The user asked about the page in front of them: leaving it would not answer that.
_THIS_PAGE = re.compile(
    r"\b(this|current) (web ?)?(page|article|post|story|thread|text)\b|\b(trang|bai|bai viet|bai bao|doan|van ban) (nay|hien tai)\b"
)


# An answer that says itself that something is missing, without the <PARTIAL> marker (live 2026-12-03:
# "The page does not state how many quizzes …" ended the request one link away from the number).
_GAP = re.compile(
    r"\b(evidence|page|pages|site|text|content|snapshot|listing|table|section)\b[^.\n]{0,60}"
    r"\b(do(es)? ?n[o']t|did not|is not|are not|cannot|only (shows?|lists?|includes?|contains?|states?|mentions?))\b"
    r"|\b(is|are|was|were) not (yet )?(stated|shown|listed|given|provided|mentioned|present|displayed|included|specified|visible|available)\b"
    r"|\bno [^\n]{0,60} (is|are|was|were) (stated|shown|listed|given|provided|mentioned|present|displayed|included|specified)\b"
    r"|\b(results?|page) (is|are) (now |still )?loading\b"
    r"|\b(trang|bang chung|noi dung|danh sach)\b[^.\n]{0,60}\b(khong|chua|chi) (co|neu|de cap|hien thi|liet ke|cho biet|cung cap)\b",
    re.I,
)


def admits_gap(answer: str) -> bool:
    from copilot.nodes.answer_plan import _fold

    return bool(_GAP.search(_fold(answer)))


def explore_state(state: CopilotState, found: str = "", citations: list[dict[str, str]] | None = None,
                  fallback: str = "") -> CopilotState | None:
    """``found`` = part of the answer (evidence on the next page); ``fallback`` = text to give if no step is
    found. They differ for "this page only lists dates": worth saying, but not evidence."""
    from copilot.nodes.answer_plan import _fold

    snapshot = state.get("dom_snapshot") or {}
    results = state.get("tool_results") or []
    if snapshot.get("v") != 2 or state.get("ui_page_answer") or state.get("ui_explore") or snapshot.get("selection"):
        return None
    if ui_agent.count_ui_results(results) >= load_config().max_ui_steps - 1:  # no step left to read the next page
        return None
    if sum(1 for r in results if r.get("explore")) >= EXPLORE_MAX or _THIS_PAGE.search(_fold(state.get("message", ""))):
        return None
    return {**state, "ui_explore": True, "ui_found": found[:FOUND_MAX_CHARS], "ui_found_citations": citations or [],
            "ui_explore_answer": found or fallback,
            "ui_retry": True, "ui_retry_hint": EXPLORE_HINT, "category": "", "status": "", "answer": "", "citations": []}


def explore_fallback(state: CopilotState) -> CopilotState:
    """No safe step toward the answer: give what the page did answer."""
    from copilot.nodes.answer_plan import PAGE_ABSTAIN_ANSWER

    # Not "question": that would plan the same page answer again.
    return {**state, "category": "answered", "status": STATUS_ANSWERED, "ui_explore": False, "ui_retry": False,
            "answer": state.get("ui_explore_answer") or PAGE_ABSTAIN_ANSWER, "citations": state.get("ui_found_citations") or []}


def found_evidence(state: CopilotState) -> list[dict]:
    """What earlier pages of this turn answered, as evidence [n1] … next to the current page."""
    snapshot = state.get("dom_snapshot") or {}
    if snapshot.get("v") != 2:
        return []
    out = []
    for r in state.get("tool_results") or []:
        o = r.get("output")
        if r.get("source") == "widget" and isinstance(o, dict) and o.get("found"):
            # The note's own citation ids belong to that page, not to this one.
            text = re.sub(r"\s*\[[a-z]{1,3}\d{0,2}\]", "", o["found"]).strip()
            out.append({"id": f"n{len(out) + 1}", "title": "Found on an earlier page of this request", "text": text, "score": 1.0})
    return out
