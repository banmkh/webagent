#!/usr/bin/env python3
"""Read or replay a stored 👎 feedback case (GET /v1/admin/ext/feedback/case → JSON file).

  python scripts/replay_case.py case.json                    # what the user asked, saw and got, per step
  python scripts/replay_case.py case.json --step 1 --body    # step 1's /v1/chat body (replayable as is)
  python scripts/replay_case.py case.json --step 1 --post http://127.0.0.1:8088   # re-run it; needs
        WA_TOKEN=<wa_pt_ token> in the environment; prints the new result next to the stored one

Each stored request is the body the extension sent for that step (page model already masked), so
replaying it against a fixed server shows whether the change helps that exact case.
"""

import argparse
import json
import os
import sys
import urllib.request


def summary(case: dict) -> None:
    print(f"turn {case.get('turn_id')}  origin {case.get('origin')}  outcome {case.get('outcome')}  "
          f"client {case.get('client_version')}  stored {case.get('ts', '')}")
    if case.get("steps_missing"):
        print("  (no steps: the server had restarted or the vote came after the buffer expired)")
    for i, st in enumerate(case.get("steps", []), 1):
        req, res = st.get("request", {}), st.get("result") or {}
        snap = req.get("dom_snapshot") or {}
        tools = [f"{t.get('tool_name')}:{'ok' if t.get('ok') else 'fail'}" for t in req.get("tool_results", [])]
        print(f"\n[{i}] {st.get('cid')}  page: {snap.get('title', '')!r} {snap.get('url', '')}")
        print(f"    message: {req.get('message', '')[:200]}")
        if tools:
            print(f"    earlier steps: {', '.join(tools)[:300]}")
        step = (res.get("plan") or {}).get("ui") or {}
        print(f"    result: {res.get('status')} {res.get('refusal_code') or ''} "
              f"{step.get('tool', '')} {json.dumps(step.get('args', {}), ensure_ascii=False)[:120]}")
        text = res.get("answer") or res.get("question") or ""
        if text:
            print(f"    text: {text[:300]}")
        calls = [e for e in st.get("events", []) if e.get("event") == "llm.call"]
        print(f"    llm calls: {len(calls)}{'  (events truncated)' if st.get('events_truncated') else ''}")
    page = case.get("final_page") or {}
    if page:
        print(f"\nfinal page when voting: {page.get('title', '')!r} {page.get('url', '')}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("--step", type=int, default=0, help="1-based step number")
    ap.add_argument("--body", action="store_true", help="print the step's /v1/chat body")
    ap.add_argument("--post", default="", help="server base URL to replay the step against")
    a = ap.parse_args()
    with open(a.case, encoding="utf-8") as f:
        case = json.load(f)
    if not a.step:
        summary(case)
        return 0
    steps = case.get("steps", [])
    if not 1 <= a.step <= len(steps):
        print(f"no step {a.step} (case has {len(steps)})", file=sys.stderr)
        return 2
    st = steps[a.step - 1]
    body = st["request"]
    if a.body or not a.post:
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0
    token = os.environ.get("WA_TOKEN", "")
    if not token:
        print("set WA_TOKEN to a wa_pt_ token for that server", file=sys.stderr)
        return 2
    req = urllib.request.Request(a.post.rstrip("/") + "/v1/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}",
                                          "X-Correlation-ID": st["cid"] + "r"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        new = json.load(r)
    print("stored:", json.dumps(st.get("result"), ensure_ascii=False)[:600])
    print("replay:", json.dumps(new, ensure_ascii=False)[:600])
    return 0


if __name__ == "__main__":
    sys.exit(main())
