"""B8 — Page-grounded questions: can the agent answer from the page the user is looking at?

33 questions over four fictional pages (contest, programming problem, product, news article), sent
as the open-web extension's Page Model v2 would send them. 11 are "deictic" ("contest này diễn ra
khi nào?", "how much is this?"): the answer needs the page AND knowing what "this" is. 9 are not
answerable from the page: the correct behaviour is to abstain.

Methods (the code under test is the real product code; only the inputs differ):
  page-blind   today's embedded path: the v1 snapshot (title, URL, interactive elements, no page
               text) → classify → KB retrieval. No KB is loaded, as on a site without docs.
  page-dump    the whole rendered page text pasted into one generic "answer from this page"
               prompt — the common way to add page context, with no planner and no evidence ids.
  ours-noplan  the PR5′ path with the classifier's answer_plan dropped (no referents, no
               standalone query): evidence + citations + abstain only.
  ours         the PR5′ path: classify + answer plan → page evidence → generate with [sN]/[fN] ids.
page-blind / page-dump / ours-noplan run on the FIRST model; `ours` runs on every BENCH_MODELS model.

Grading is mechanical: every fact group must appear in the answer (diacritic / number-format
tolerant); an unanswerable question is correct only when the agent abstains. Also reported:
referent accuracy (deictic, ours only — the plan's resolved referent or standalone query names the
page entity), cited-answer rate, LLM calls, $/request, latency.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import secrets
from unittest.mock import patch

from common import (
    ROOT, Run, fold, gather_limited, limit, load_json, mcnemar, method_summary, metered, models, out_dir, rate,
    use_model,
)

from copilot import llm
from copilot.config import load_config
from copilot.graph import run_chat
from copilot.i18n import localize
from copilot.knowledge import ABSTAIN_ANSWER
from copilot.nodes import answer_plan as ap
from copilot.nodes.answer_plan import PAGE_ABSTAIN_ANSWER
from copilot.nodes.generate import _ABSTAIN_SENTINEL
from copilot.ui_agent import parse_snapshot
from copilot.ui_origin import OriginPolicy
from copilot.ui_page_model import parse_v2, render_v2

EXT = OriginPolicy(mode="extension")
HC = {"session_ref": "b8", "page_url": ""}
DUMP_SYSTEM = (
    "You are a browser assistant. The user is looking at the web page below and asks about it. "
    "Answer briefly, in the user's language, using only the page. If the page does not contain "
    f"the answer, respond with exactly: {_ABSTAIN_SENTINEL}"
)
_EL_DEFAULTS = {
    "type": "", "role": "", "label": "", "name": "", "dom_key": "", "placeholder": "", "autocomplete": "",
    "href": "", "target_blank": False, "in_form": False, "form_method": "", "form_action": "", "data_hint": "",
    "sensitive": False, "disabled": False, "options": [], "region": 0, "frame": 0, "in_shadow": False,
}


def raw_v2(page: dict) -> dict:
    els = []
    for e in page["elements"]:
        e = {**_EL_DEFAULTS, **e}
        if e["href"].startswith("/"):
            e["href"] = page["origin"] + e["href"]
        els.append(e)
    return {"v": 2, "origin": page["origin"], "url": page["url"], "title": page["title"], "truncated": False,
            "page_type": page["page_type"], "regions": [{"role": "main", "label": "", "unsupported": False}],
            "main_text": page["main_text"], "facts": page["facts"], "selection": "", "elements": els}


def raw_v1(page: dict) -> dict:
    keep = ("origin", "url", "title", "truncated", "elements")
    return {k: v for k, v in raw_v2(page).items() if k in keep} | {
        "elements": [{k: v for k, v in e.items() if k not in ("region", "frame", "in_shadow")} for e in raw_v2(page)["elements"]]}


def norm(s: str) -> str:
    s = s.lower().replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", s)


def has(fact: str, ans: str) -> bool:
    f, t = norm(fact), norm(ans)
    if f in t or fold(f) in fold(t):
        return True
    digits = lambda x: re.sub(r"(?<=\d)[.,\s](?=\d{3}(?!\d))", "", x)  # 5.000.000 / 5,000 → 5000000 / 5000
    return digits(f) in digits(t) and any(c.isdigit() for c in f)


def is_abstain(answer: str) -> bool:
    a = (answer or "").strip()
    fixed = {PAGE_ABSTAIN_ANSWER, ABSTAIN_ANSWER} | {localize(x, "đúng") for x in (PAGE_ABSTAIN_ANSWER, ABSTAIN_ANSWER)}
    return not a or a in fixed or _ABSTAIN_SENTINEL in a


def grade(q: dict, answer: str, abstained: bool) -> bool:
    if q["type"] == "neg":
        return abstained
    if abstained:
        return False
    return all(any(has(alt, answer) for alt in group) for group in q["facts"])


def state_for(q: dict, snapshot: dict) -> dict:
    return {"message": q["q"], "host_context": HC, "tools": {}, "tool_specs": {}, "history": [], "tool_results": [],
            "authenticated": True, "auth_user_ref": "b8", "auth_roles": [], "auth_bearer": "",
            "correlation_id": f"b8-{q['id']}-{secrets.token_hex(3)}", "ui_policy": EXT, "dom_snapshot": snapshot}


async def run_product(q: dict, page: dict, method: str) -> dict:
    cfg = load_config()
    if method == "page-blind":
        snap = parse_snapshot(raw_v1(page), cfg, EXT)
    else:
        snap = parse_v2(raw_v2(page), cfg, EXT)
    result, final = await run_chat(state_for(q, snap))
    answer = result.answer or result.question or ""
    plan = final.get("answer_plan") or {}
    resolved = " ".join(r.get("resolved", "") for r in plan.get("referents") or []) + " " + plan.get("standalone_query", "")
    return {"answer": answer[:600], "status": result.status, "abstained": result.status != "answered" or is_abstain(answer),
            "cited": bool(result.citations), "n_evidence": len(final.get("rag_results") or []),
            "resolved": resolved.strip()[:300], "category": final.get("category", "")}


async def run_dump(q: dict, page: dict) -> dict:
    snap = parse_v2(raw_v2(page), load_config(), EXT)
    msgs = [{"role": "system", "content": DUMP_SYSTEM},
            {"role": "system", "content": render_v2(snap, secrets.token_hex(8))},
            {"role": "user", "content": q["q"]}]
    raw = (await llm.chat_completion(msgs, temperature=0.0, max_tokens=400)).strip()
    return {"answer": raw[:600], "status": "answered", "abstained": is_abstain(raw), "cited": False,
            "n_evidence": 0, "resolved": "", "category": "question"}


async def answer(q: dict, page: dict, method: str) -> dict:
    if method == "page-dump":
        return await run_dump(q, page)
    return await run_product(q, page, method)  # ours-noplan: main() patches validate_plan around the sweep


def referent_ok(q: dict, out: dict) -> bool:
    return fold(q["referent"]) in fold(out.get("resolved", ""))


def summarize(qs, outs, meters) -> tuple[dict, list[bool]]:
    ok = [grade(q, o["answer"], o["abstained"]) for q, o in zip(qs, outs)]
    pos = [(o, k) for q, o, k in zip(qs, outs, ok) if q["type"] != "neg"]
    neg = [o for q, o in zip(qs, outs) if q["type"] == "neg"]
    deictic = [(q, o) for q, o in zip(qs, outs) if q["type"] == "deictic"]
    by_type: dict[str, list[bool]] = {}
    for q, k in zip(qs, ok):
        by_type.setdefault(q["type"], []).append(k)
    answered = [o for o in outs if not o["abstained"]]
    return method_summary(
        [m for m in meters if m is not None and m.calls],
        accuracy=rate(ok),
        answerable_accuracy=rate([k for _, k in pos]),
        abstain_on_unanswerable=rate([o["abstained"] for o in neg]),
        false_abstain=rate([o["abstained"] for o, _ in pos]),
        referent_accuracy=rate([referent_ok(q, o) for q, o in deictic]),
        cited_answer_rate=rate([o["cited"] for o in answered]) if answered else None,
        by_type={t: round(sum(v) / len(v), 3) for t, v in sorted(by_type.items())},
        no_llm_call_replies=sum(1 for m in meters if m is not None and not m.calls),
    ), ok


async def main() -> None:
    data = load_json("page_questions.json")
    pages, qs = data["pages"], limit(data["questions"])

    def no_kb():
        raise RuntimeError("Knowledge index is not initialized")

    run = Run("b8_page", out_dir())
    methods, flags = {}, {}
    conc = int(os.environ.get("BENCH_CONC", "4"))
    with patch.object(ap, "get_knowledge_index", no_kb), patch("copilot.nodes.retrieve.get_knowledge_index", no_kb):
        for mi, m in enumerate(models()):
            use_model(m)
            plan = ["page-blind", "page-dump", "ours-noplan", "ours"] if mi == 0 else ["ours"]
            for name in plan:
                async def one(q, name=name):
                    out, meter = await metered(lambda: answer(q, pages[q["page"]], name))
                    return out or {"answer": "", "status": "error", "abstained": False, "cited": False, "n_evidence": 0,
                                   "resolved": "", "category": "", "error": meter.error}, meter

                real = ap.validate_plan
                drop = patch.object(ap, "validate_plan", lambda raw, state: real(None, state))
                # One patch around the whole concurrent sweep: a per-question patch interleaves
                # across tasks and leaks the stub into later methods.
                with (drop if name == "ours-noplan" else contextlib.nullcontext()):
                    res = await gather_limited(qs, one, conc)
                outs, meters = [x[0] for x in res], [x[1] for x in res]
                key = f"{name}:{m.tag}"
                methods[key], flags[key] = summarize(qs, outs, meters)
                for q, o, mt, k in zip(qs, outs, meters, flags[key]):
                    run.row(method=name, model=m.id, id=q["id"], page=q["page"], type=q["type"], correct=k, meter=mt, **o)
                print(key, methods[key]["accuracy"]["rate"], flush=True)
    first = models()[0].tag if models() else ""
    tests = {f"ours vs {b}": mcnemar(flags[f"ours:{first}"], flags[f"{b}:{first}"])
             for b in ("page-blind", "page-dump", "ours-noplan") if f"{b}:{first}" in flags}
    run.summary = {"n_questions": len(qs), "n_pages": len(pages), "methods": methods, "paired_tests": tests,
                   "primary_metric": "accuracy"}
    print(run.save())


if __name__ == "__main__":
    asyncio.run(main())
