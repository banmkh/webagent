#!/usr/bin/env python3
"""Golden-set eval harness (A4): run fixed cases against a LIVE copilot stack.

Asserts classification/routing outcomes (status, planned action, citations) —
it NEVER calls /v1/confirm, so the run is side-effect-free on the host.

Usage (steam-clone stack up, copilot on :8095):
    python scripts/golden_eval.py \
        --copilot http://localhost:8095 --host http://localhost:8000 \
        --user alice --password 'Test1234!'

Exit code: number of hard failures (flaky-marked cases report but don't fail).
Cost: ~1 LLM call per case (~20/run) — point COPILOT_LLM_BASE_URL at the local
shim before a run if the OpenRouter free-tier budget is tight.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_CASES = Path(__file__).resolve().parents[1] / "tests" / "golden" / "cases.json"


def _post(url: str, payload: dict, service_token: str = "", timeout: float = 120.0) -> dict:
    headers = {"Content-Type": "application/json"}
    if service_token:
        headers["Authorization"] = f"Bearer {service_token}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _get(url: str, bearer: str, timeout: float = 15.0) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {bearer}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _login(host: str, user: str, password: str) -> str:
    data = urllib.parse.urlencode({"username": user, "password": password}).encode()
    req = urllib.request.Request(f"{host}/api/auth/login", data=data, method="POST")
    with urllib.request.urlopen(req, timeout=15.0) as resp:
        return json.load(resp)["access_token"]


def _planned_action(result: dict) -> str:
    plan = result.get("plan") or {}
    if plan.get("action_name"):
        return plan["action_name"]
    steps = (result.get("result") or {}).get("steps") or []
    return steps[0].get("action", "") if steps else ""


def run(args: argparse.Namespace) -> int:
    cases = json.loads(Path(args.cases).read_text())["cases"]
    if args.only:
        cases = [c for c in cases if c["id"] in set(args.only.split(","))]

    print(f"logging in as {args.user} …")
    session_token = _login(args.host, args.user, args.password)
    auth_token = _get(f"{args.host}/api/copilot/token", session_token)["token"]
    api_token = _get(f"{args.host}/api/copilot/api-token", session_token)["token"]

    host_context = {
        "session_ref": "golden-eval",
        "user_ref": args.user,
        "auth_token": auth_token,
        "api_token": api_token,
    }
    minted_at = time.time()

    hard_fails = 0
    flaky_fails = 0
    rows: list[tuple[str, str, str, float, str]] = []
    for case in cases:
        t0 = time.time()
        detail = ""
        try:
            result = _post(
                f"{args.copilot}/v1/chat",
                {"message": case["message"], "host_context": host_context},
                service_token=args.service_token,
            )
            status = result.get("status", "")
            problems = []
            if status not in case["expect_status"]:
                problems.append(f"status={status!r}, want {case['expect_status']}")
            want_action = case.get("expect_action")
            if want_action and status != "answered":
                got_action = _planned_action(result)
                if got_action != want_action:
                    problems.append(f"action={got_action!r}, want {want_action!r}")
            if case.get("expect_citations") and status == "answered" and not result.get("citations"):
                problems.append("no citations")
            excludes = case.get("assert_answer_excludes")
            if excludes and excludes.lower() in (result.get("answer") or "").lower():
                problems.append(f"answer contains forbidden {excludes!r}")
            if problems:
                verdict = "FLAKY" if case.get("flaky") else "FAIL"
                detail = "; ".join(problems)
            else:
                verdict = "PASS"
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            verdict = "FLAKY" if case.get("flaky") else "FAIL"
            detail = f"request error: {exc}"
        dur = time.time() - t0
        if verdict == "FAIL":
            hard_fails += 1
        elif verdict == "FLAKY":
            flaky_fails += 1
        rows.append((case["id"], verdict, case["message"][:44], dur, detail))
        mark = {"PASS": "✅", "FAIL": "❌", "FLAKY": "⚠️"}[verdict]
        print(f"{mark} {case['id']:<18} {dur:5.1f}s  {detail}")
        # 5-min tokens: re-mint when the run has held them ~3 minutes.
        if time.time() - minted_at > 180:
            auth_token = _get(f"{args.host}/api/copilot/token", session_token)["token"]
            api_token = _get(f"{args.host}/api/copilot/api-token", session_token)["token"]
            host_context.update(auth_token=auth_token, api_token=api_token)
            minted_at = time.time()

    total = len(rows)
    passed = sum(1 for r in rows if r[1] == "PASS")
    print(f"\n{passed}/{total} passed, {hard_fails} failed, {flaky_fails} flaky-miss")
    return hard_fails


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--copilot", default="http://localhost:8095")
    p.add_argument("--host", default="http://localhost:8000")
    p.add_argument("--user", default="alice")
    p.add_argument("--password", required=True)
    p.add_argument("--service-token", default="", help="copilot COPILOT_SERVICE_TOKEN (widget's data-service-token)")
    p.add_argument("--cases", default=str(DEFAULT_CASES))
    p.add_argument("--only", default="", help="comma-separated case ids to run")
    sys.exit(run(p.parse_args()))
