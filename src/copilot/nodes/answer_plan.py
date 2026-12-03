"""Answer planner (PR5′): answer a question from the page the user is on, the KB, or one linked page.

Plan: helpdesk-vault/plans/page-aware-planner-aws.md. Runs only when the request carries Page Model
v2 page text (open-web extension); every other question keeps the classify → retrieve → generate
path unchanged.

The PLAN comes from the classify call (no extra LLM call): which page thing a mention refers to
("contest này" → "Khai Xuân 2026"), a standalone query, and ≤ 3 steps over the sources OFFERED for
this request:

  page     the page's sections / facts / selection             → evidence [sN] [fN] [sel]
  kb       the site's knowledge base (only if it has content)  → evidence [kN]
  ui_read  open ONE same-site link to read the page it leads to (extension loop; only before any
           UI step of this question) → an L1 ui_click; the answer comes on the next snapshot

The plan is untrusted model output — page text may have steered it — so it is VALIDATED here:
unknown or un-offered sources are dropped, a ui_read must be a same-origin, same-tab link whose
server-evaluated level is L1 (anything else is dropped, never escalated), at most one ui_read and
three steps. An empty or invalid plan falls back to [page, kb]. Evidence is gathered in code
(deterministic ranking, no LLM); with no evidence at all the answer is the page abstain sentence
with zero further LLM calls. generate_node then answers ONLY from the evidence and keeps only the
citation ids it was given.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from copilot import ui_agent
from copilot.chain import FOUND_MAX_CHARS
from copilot.config import load_config
from copilot.knowledge import get_knowledge_index
from copilot.knowledge.chunker import display_title
from copilot.nodes.explore import explore_state, found_evidence
from copilot.result import STATUS_ANSWERED, STATUS_REREAD
from copilot.site_profile import site_profile
from copilot.state import CopilotState
from copilot.ui_origin import guide_for
from copilot.ui_page_model import has_page_text

PAGE_ABSTAIN_ANSWER = "I couldn't find that on this page."
MAX_STEPS = 3
MAX_KB_EVIDENCE = 4
WHOLE_PAGE_SECTIONS = 10  # page-model.ts MIN_SECTIONS: below this many, no section was left out
SOURCES = ("page", "kb", "ui_read")

_STOP = frozenset(
    "the a an of is are was what how much many does do did to in on for this that these those and or "
    "me my it its be can i you your with from at by when where which who whom why there here about "
    "cai nay la gi bao nhieu co khong cua va cho toi minh ban nao o dau khi luc may duoc".split()
)


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "").replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def _tokens(s: str) -> list[str]:
    return [t for t in re.split(r"[^\w]+", _fold(s)) if len(t) >= 2 and t not in _STOP]


def _score(query_toks: list[str], text: str) -> float:
    if not query_toks:
        return 0.0
    hay = set(_tokens(text))
    return sum(1.0 for t in set(query_toks) if t in hay) / len(set(query_toks))


# ── offered sources + validation ───────────────────────────────────────────────────────


def _kb_has_content() -> bool:
    try:
        idx = get_knowledge_index()
    except RuntimeError:
        return False
    for attr in ("size", "__len__"):
        fn = getattr(idx, attr, None)
        if callable(fn):
            try:
                return int(fn()) > 0
            except Exception:  # noqa: BLE001 — a store that cannot count is treated as present
                return True
    return True


def offered_sources(state: CopilotState) -> tuple[str, ...]:
    """What the planner may use for THIS request (also what the classify prompt lists)."""
    snapshot = state.get("dom_snapshot")
    out: list[str] = []
    if has_page_text(snapshot):
        out.append("page")
    if _kb_has_content():
        out.append("kb")
    if snapshot is not None and ui_agent.count_ui_results(state.get("tool_results") or []) == 0:
        out.append("ui_read")
    return tuple(out)


def _ui_read_ok(state: CopilotState, ref: str) -> bool:
    """A ui_read target must be a same-origin link the server itself rates L1 (a new-tab link of
    the same site opens in this tab)."""
    snapshot = state.get("dom_snapshot") or {}
    el = (snapshot.get("elements") or {}).get(ref)
    if not el or el.get("tag") != "a" or el.get("in_form"):
        return False
    if not el.get("href_origin") or el["href_origin"] != snapshot.get("origin"):
        return False
    try:
        bound = ui_agent.bind_step(
            "ui_click", {"target": ref}, snapshot,
            guide_for(snapshot.get("origin", ""), state.get("ui_policy"), site_profile().ui_guide),
            [state.get("message", "")],
        )
    except ui_agent.UiRefusal:
        return False
    return int(bound.action.sensitivity) == 1


def validate_plan(raw: Any, state: CopilotState) -> dict[str, Any]:
    """Untrusted classify output → {referents, standalone_query, steps} using offered sources only."""
    offered = offered_sources(state)
    plan = raw if isinstance(raw, dict) else {}
    query = plan.get("standalone_query")
    query = query.strip()[:500] if isinstance(query, str) else ""
    referents = []
    for r in plan.get("referents") or []:
        if isinstance(r, dict) and isinstance(r.get("mention"), str) and isinstance(r.get("resolved"), str):
            referents.append({"mention": r["mention"][:80], "resolved": r["resolved"][:200]})
        if len(referents) >= 5:
            break
    steps: list[dict[str, str]] = []
    reads = 0
    for s in plan.get("steps") or []:
        if not isinstance(s, dict) or s.get("source") not in offered:
            continue
        step = {"source": s["source"], "query": str(s.get("query") or "")[:300]}
        if s["source"] == "ui_read":
            ref = str(s.get("ref") or "")
            if reads or not _ui_read_ok(state, ref):
                continue
            step["ref"] = ref
            reads += 1
        steps.append(step)
        if len(steps) >= MAX_STEPS:
            break
    if not any(s["source"] in ("page", "kb") for s in steps) and not reads:
        steps = [{"source": src, "query": ""} for src in ("page", "kb") if src in offered]
    pq = plan.get("page_query")
    page_query = re.sub(r"[\x00-\x1f\x7f<>]", " ", pq).strip()[:120] if isinstance(pq, str) else ""
    return {"referents": referents, "standalone_query": query, "steps": steps, "page_query": page_query}


# ── evidence ──────────────────────────────────────────────────────────────────────────


def page_evidence(snapshot: dict[str, Any], query: str) -> list[dict[str, Any]]:
    """All of the page's selection, facts and sections — the client already capped them at 24
    sections / 6000 chars, chosen around the question — most relevant first. Score 1.0: this is
    the page itself, not a similarity hit, so the critic's strong-evidence skip applies."""
    toks = _tokens(query)
    url = f"{snapshot.get('origin', '')}{snapshot.get('route', '')}"
    title = snapshot.get("title") or "this page"
    items: list[dict[str, Any]] = []
    if snapshot.get("selection"):
        items.append({"id": "sel", "title": "Text you selected", "text": snapshot["selection"], "score": 1.0, "url": url})
    for f in snapshot.get("facts") or []:
        text = f"{f['label']}: {f['value']}" if f["label"] else f["value"]
        items.append({"id": f["id"], "title": f"{title} — {f['kind']}", "text": text, "score": 1.0, "url": url,
                      "_rank": _score(toks, f"{f['kind']} {text}")})
    sections = snapshot.get("sections") or []
    ranked = sorted(enumerate(sections), key=lambda x: (-_score(toks, f"{x[1]['heading']} {x[1]['text']}"), x[0]))
    for _, s in ranked:
        items.append({"id": s["id"], "title": s["heading"] or title, "text": s["text"], "score": 1.0, "url": url})
    for it in items:
        it.pop("_rank", None)
    return items


def kb_evidence(query: str) -> list[dict[str, Any]]:
    try:
        results = get_knowledge_index().retrieve(query)
    except RuntimeError:
        return []
    base = load_config().source_base_url
    out = []
    for k, (chunk, score) in enumerate(results[:MAX_KB_EVIDENCE], start=1):
        url = getattr(chunk, "url", "") or (base.rstrip("/") + "/" + chunk.source.lstrip("/") if base else "")
        out.append({"id": f"k{k}", "title": display_title(chunk), "text": chunk.text, "score": float(score),
                    "source": chunk.source, "url": url})
    return out


def reread_state(state: CopilotState, found: str = "") -> CopilotState | None:
    """The page answer found nothing: read the page ONCE more, picking its text with keywords in
    the page's own language. The client chose the text it sent with the user's words, which miss
    on a page in another language (a Vietnamese question on an English article) or deep in a long
    page. Read-only: no element, no DOM action. Never on a loop stop (plan._ui_stop) or twice."""
    snapshot = state.get("dom_snapshot") or {}
    plan = state.get("answer_plan") or {}
    pq = plan.get("page_query") or ""
    if snapshot.get("v") != 2 or not pq or state.get("ui_page_answer"):
        return None
    if any(r.get("tool_name") == "page_reread" for r in state.get("tool_results") or []):
        return None
    if _fold(pq) == _fold(state.get("message", "")):
        return None
    sections = snapshot.get("sections") or []
    if len(sections) < WHOLE_PAGE_SECTIONS and not any("…" in s["text"] for s in sections if s["heading"] != "Header / footer"):
        return None  # nothing was left out or cut: a second read would bring the same text
    return {**state, "status": STATUS_REREAD, "read_query": pq, "ui_found": found[:FOUND_MAX_CHARS], "answer": "", "citations": []}


async def answer_plan_node(state: CopilotState) -> CopilotState:
    snapshot = state.get("dom_snapshot") or {}
    plan = validate_plan(state.get("answer_plan"), state)
    query = plan["standalone_query"] or state.get("retrieval_query") or state.get("message", "")

    read = next((s for s in plan["steps"] if s["source"] == "ui_read"), None)
    if read is not None:
        # Open the linked page; the loop sends its snapshot next and this question is answered
        # there (ui_read is no longer offered once a UI step of this question has run).
        return {**state, "answer_plan": plan, "category": "action", "action_name": "ui_click",
                "action_args": {"target": read["ref"]}, "chain": True}

    evidence: list[dict[str, Any]] = []
    for step in plan["steps"]:
        q = step["query"] or query
        if step["source"] == "page" and not any(e["id"] in ("sel",) or e["id"][0] in "sf" for e in evidence):
            evidence += page_evidence(snapshot, q)
        elif step["source"] == "kb" and not any(e["id"].startswith("k") for e in evidence):
            evidence += kb_evidence(q)

    evidence += found_evidence(state)

    if not evidence:
        again = reread_state({**state, "answer_plan": plan}) or explore_state({**state, "answer_plan": plan})
        if again is not None:
            return again
        return {**state, "answer_plan": plan, "context_kind": "page", "rag_results": [], "citations": [],
                "status": STATUS_ANSWERED, "answer": state.get("ui_stop_text") or PAGE_ABSTAIN_ANSWER}
    return {**state, "answer_plan": plan, "context_kind": "page", "retrieval_query": query,
            "rag_results": evidence, "citations": []}
