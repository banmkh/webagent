#!/usr/bin/env python3
"""Print a readable timeline from a COPILOT_TRACE_LOG file.

  python scripts/trace_view.py trace.jsonl                 # last 20 requests, one line each
  python scripts/trace_view.py trace.jsonl --cid <cid>     # every event of one request
  python scripts/trace_view.py trace.jsonl --session <s>   # one session's timeline
  python scripts/trace_view.py trace.jsonl --follow        # tail -f style
"""

import argparse
import json
import sys
import time
from collections import OrderedDict
from datetime import datetime

KEYS = ("message", "category", "action_name", "tool_name", "status", "status_code", "refusal_code",
        "sensitivity", "model", "latency_ms", "duration_ms", "prompt_tokens", "completion_tokens",
        "cost_usd", "error", "answer", "data")


def fmt(ev: dict) -> str:
    t = datetime.fromtimestamp(ev.get("ts", 0)).strftime("%H:%M:%S.%f")[:-3]
    bits = []
    for k in KEYS:
        v = ev.get(k)
        if v in (None, "", [], {}):
            continue
        s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
        bits.append(f"{k}={s[:120]}")
    return f"{t} #{ev.get('seq', '-'):<3} {ev.get('event', ''):<18} {' '.join(bits)}"


def load(path: str) -> list[dict]:
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--cid")
    ap.add_argument("--session")
    ap.add_argument("--last", type=int, default=20)
    ap.add_argument("--follow", action="store_true")
    a = ap.parse_args()
    if a.follow:
        with open(a.path, encoding="utf-8") as f:
            f.seek(0, 2)
            while True:
                line = f.readline()
                if not line:
                    time.sleep(0.5)
                    continue
                try:
                    print(fmt(json.loads(line)), flush=True)
                except ValueError:
                    pass
    evs = load(a.path)
    if a.cid or a.session:
        for ev in evs:
            if (a.cid and ev.get("cid") != a.cid) or (a.session and ev.get("session") != a.session):
                continue
            print(f"{ev.get('cid', '')[:8]} " + fmt(ev) if a.session else fmt(ev))
        return
    reqs: "OrderedDict[str, list[dict]]" = OrderedDict()
    for ev in evs:
        reqs.setdefault(ev.get("cid", "?"), []).append(ev)
    for cid, group in list(reqs.items())[-a.last:]:
        first, last = group[0], group[-1]
        llm = [e for e in group if e.get("event") == "llm.call"]
        cost = sum(e.get("cost_usd") or 0 for e in llm)
        t = datetime.fromtimestamp(first.get("ts", 0)).strftime("%m-%d %H:%M:%S")
        print(f"{t} {cid[:8]} {first.get('path', ''):<22} session={first.get('session', '')} "
              f"msg={str(first.get('message', ''))[:50]!r} → {last.get('status', last.get('status_code', ''))} "
              f"llm={len(llm)} ${cost:.6f} {last.get('latency_ms', '')}ms")


if __name__ == "__main__":
    sys.exit(main())
