#!/usr/bin/env python3
"""Measure LLM cost of the DOM-agent loop against the host-API (approach 1) baseline.

Two sub-commands, stdlib only:

  table    Aggregate the per-request `llm_usage` lines the server appends to COPILOT_USAGE_LOG
           into a markdown table (median LLM calls / tokens / steps per task, mode and guide).
           Loops are the correlation-id groups `ui-<loop>-s<k>` / `api-<loop>-s<k>`; they are
           labelled C/D/E/P in first-seen order from --order (the widget cannot know the task).

  api-run  Drive a host_delegated server through a fixed API-tool catalog (add_to_cart,
           update_shipping, place_order) the way a host backend would, tagging each request
           `X-Correlation-ID: api-<loop>-s<k>`. Every /v1/chat and /v1/confirm round-trip counts
           as one LLM call (an upper bound), and --max-llm-calls (default 20) stops the run
           BEFORE a request that would exceed the budget.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable

CORRELATION_RE = re.compile(r"^(ui|api|ext)-([0-9A-Za-z_-]+?)-s(\d+)$")
MAX_STEPS_PER_RUN = 5  # also the server's tool_results cap without a snapshot

TASKS = {
    "C": "Add the blue shirt to the cart",
    "D": "Fill my shipping info: name Nguyen Van A, phone 0901234567, email a@example.com, "
         "address 12 Ly Thuong Kiet, postal code 100000",
    "E": "Open the blue shirt, choose size M, add it to the cart, then place the order",
}

TOOLS = [
    {
        "name": "add_to_cart", "description": "Add a product to the shopping cart.", "sensitivity": "L1",
        "args": [{"name": "product", "required": True}, {"name": "size", "required": False}],
    },
    {
        "name": "update_shipping", "description": "Save the user's shipping information.", "sensitivity": "L1",
        "args": [{"name": n, "required": True} for n in ("fullname", "phone", "email", "address", "postal_code")],
    },
    {"name": "place_order", "description": "Place the order for the cart.", "sensitivity": "L2", "args": []},
]

Http = Callable[[str, dict, dict], dict]


# ── table ─────────────────────────────────────────────────────────────────────


def load_usage(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("event") == "llm_usage":
                rows.append(row)
    return rows


def group_loops(rows: list[dict]) -> list[dict]:
    """One entry per loop id, in first-seen order, summing its requests."""
    loops: dict[str, dict] = {}
    for row in rows:
        m = CORRELATION_RE.match(str(row.get("correlation_id", "")))
        if not m:
            continue
        loop = loops.setdefault(m.group(2), {
            "mode": m.group(1), "guide": False, "llm_calls": 0, "prompt_tokens": 0,
            "completion_tokens": 0, "steps": 0,
        })
        loop["guide"] = loop["guide"] or bool(row.get("guide"))
        loop["llm_calls"] += int(row.get("llm_calls", 0))
        loop["prompt_tokens"] += int(row.get("prompt_tokens", 0))
        loop["completion_tokens"] += int(row.get("completion_tokens", 0))
        loop["steps"] += 1
    return list(loops.values())


def _med(values: list[int]) -> str:
    m = statistics.median(values)
    return str(int(m)) if m == int(m) else f"{m:.1f}"


def build_table(rows: list[dict], order: list[str]) -> str:
    groups: dict[tuple[str, str, bool], list[dict]] = {}
    for i, loop in enumerate(group_loops(rows)):
        task = order[i] if i < len(order) else "?"
        groups.setdefault((task, loop["mode"], loop["guide"]), []).append(loop)
    lines = [
        "| task | mode | guide | runs | median llm_calls | median prompt_tokens | median completion_tokens | median steps |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for (task, mode, guide), loops in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0])):
        lines.append(
            f"| {task} | {mode} | {'yes' if guide else 'no'} | {len(loops)} "
            f"| {_med([l['llm_calls'] for l in loops])} | {_med([l['prompt_tokens'] for l in loops])} "
            f"| {_med([l['completion_tokens'] for l in loops])} | {_med([l['steps'] for l in loops])} |"
        )
    return "\n".join(lines)


# ── api-run ───────────────────────────────────────────────────────────────────


def _post_json(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", **headers},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read())
        except (ValueError, OSError):
            return {"status": "error", "http_status": exc.code}


def api_run(
    api_base: str, token: str, task: str, runs: int, max_llm_calls: int = 20,
    http: Http = _post_json, out: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Run `runs` loops of `task`; total /v1/chat + /v1/confirm requests never exceed the budget."""
    base = api_base.rstrip("/")
    headers = {"Authorization": f"Bearer {token}"}
    calls = 0
    completed = 0
    budget_hit = False

    for _ in range(runs):
        loop_id = str(uuid.uuid4())
        host_context = {"session_ref": f"bench-{loop_id}", "user_ref": "bench"}
        tool_results: list[dict] = []
        step = 0
        while step < MAX_STEPS_PER_RUN:
            if calls + 1 > max_llm_calls:
                budget_hit = True
                break
            calls += 1
            result = http(
                base + "/v1/chat",
                {"message": TASKS[task], "host_context": host_context, "tools": TOOLS, "tool_results": tool_results},
                {**headers, "X-Correlation-ID": f"api-{loop_id}-s{step}"},
            )
            step += 1
            status = result.get("status")
            if status == "needs_confirmation":
                if calls + 1 > max_llm_calls:
                    budget_hit = True
                    break
                calls += 1
                result = http(
                    f"{base}/v1/confirm/{result['plan']['plan_id']}",
                    {"host_context": host_context},
                    {**headers, "X-Correlation-ID": f"api-{loop_id}-s{step - 1}"},
                )
                status = result.get("status")
            if status != "execute":
                out(f"run {completed + 1}: stopped on status={status!r}")
                break
            tool_results.append({
                "plan_id": result.get("plan_id", ""), "tool_name": result.get("tool_name", ""),
                "args": result.get("args") or {}, "ok": True, "output": {"ok": True},
            })
        if budget_hit:
            out(f"LLM call budget of {max_llm_calls} reached; stopping before the next request")
            break
        completed += 1
    return {"runs_completed": completed, "calls": calls, "budget_hit": budget_hit}


# ── CLI ───────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("table", help="aggregate COPILOT_USAGE_LOG into a markdown table")
    t.add_argument("--log", required=True)
    t.add_argument("--order", default="", help="comma list labelling loops in first-seen order, e.g. C,C,D,E")
    r = sub.add_parser("api-run", help="approach-1 baseline against a host_delegated server")
    r.add_argument("--api-base", required=True)
    r.add_argument("--token", required=True)
    r.add_argument("--task", required=True, choices=sorted(TASKS))
    r.add_argument("--runs", type=int, default=1)
    r.add_argument("--max-llm-calls", type=int, default=20)
    args = parser.parse_args(argv)

    if args.cmd == "table":
        order = [x.strip() for x in args.order.split(",") if x.strip()]
        print(build_table(load_usage(args.log), order))
        return 0
    summary = api_run(args.api_base, args.token, args.task, args.runs, args.max_llm_calls)
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
