#!/usr/bin/env python3
"""Extension benchmark against a REAL WebAgent server (live LLM — costs money).

Loads the bench build of the extension into Chrome for Testing, signs in with a bench account
token, and runs every task in bench/ext/tasks.json N times through the panel's bench-only
`?tab&autostart&rid` hook. Between runs the extension worker is restarted and session storage
cleared, so no conversation history leaks from one run into the next.

Per run it records: outcome (done / handoff / stopped / timeout), success against the task's check,
UI steps, confirm clicks, wall time, and — from the server's usage log, joined on the correlation
id `ext-<rid>-s<k>` — chat requests, LLM calls, tokens and billed USD. A hard budget stops the run.

Usage:
  python3 scripts/ext_bench.py --backend https://host --token-file F --reps 3 --budget 1.0 \\
      [--usage-cmd "ssh webagent sudo docker exec aws-copilot-1 cat /var/log/copilot/usage.jsonl"] \\
      [--only id,id] [--out DIR] [--no-build] [--headed]
The token file holds one `wa_pt_…` token (chmod 600); it is never printed or written to the report.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import os
import secrets
import shlex
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from ext_e2e import Browser, find_chrome  # noqa: E402

STATE_JS = """(() => {
  const MSG = %s;
  const ts = [...document.querySelectorAll('.turn')];
  const idx = ts.map(t => t.dataset.role === 'user' && t.querySelector('.turn-text').textContent === MSG).lastIndexOf(true);
  const after = idx >= 0 ? ts.slice(idx + 1) : [];
  const last = after.at(-1);
  return {
    started: idx >= 0,
    done: !!last && ['assistant', 'system'].includes(last.dataset.role) && !document.querySelector('[data-action=stop]')
          && !document.querySelector('.card') && !document.querySelector('.handoff'),
    card: !!document.querySelector('.card [data-action=confirm]'),
    handoff: !!document.querySelector('.handoff'),
    steps: after.filter(t => t.dataset.role === 'step').map(t => t.textContent),
    last_role: last ? last.dataset.role : '',
    answer: last ? last.querySelector('.turn-text').textContent : '',
  };
})()"""


ABSTAIN_RE = re.compile(
    r"couldn.t find|could not find|don.t have (enough )?information|not (mentioned|listed|stated|available) on|"
    r"no information|does not (say|mention|list)|doesn.t (say|mention|list)|không tìm thấy|không có thông tin",
    re.IGNORECASE,
)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - r) / d, (c + r) / d)


def load_usage(cmd: str) -> list[dict]:
    if not cmd:
        return []
    out = subprocess.run(shlex.split(cmd), capture_output=True, text=True, timeout=60)
    rows = []
    for line in out.stdout.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("event") == "llm_usage" and str(r.get("correlation_id", "")).startswith("ext-"):
            rows.append(r)
    return rows


def usage_for(rows: list[dict], rid: str) -> dict:
    mine = [r for r in rows if r["correlation_id"].startswith(f"ext-{rid}-s")]
    return {
        "chat_requests": len(mine),
        "llm_calls": sum(r.get("llm_calls", 0) for r in mine),
        "prompt_tokens": sum(r.get("prompt_tokens", 0) for r in mine),
        "completion_tokens": sum(r.get("completion_tokens", 0) for r in mine),
        "cost_usd": round(sum(r.get("cost_usd", 0.0) for r in mine), 6),
        "cost_missing": sum(r.get("cost_missing", 0) for r in mine),
        "statuses": [r.get("status", "") for r in mine],
    }


class Bench:
    def __init__(self, br: Browser, backend: str, token: str):
        self.br, self.backend, self.token = br, backend, token

    def fresh_worker(self) -> None:
        """Sign in, clear the loop/conversation, and restart the worker (empty in-memory state)."""
        sw = self.br.sw()
        auth = {"token": self.token, "kind": "account", "username": "bench"}
        sw.ev("chrome.storage.session.clear().then(() => chrome.storage.local.set(%s))"
              % json.dumps({"auth": auth, "backend": self.backend}))
        sw.close()
        blank = self.br.open("about:blank")
        blank.cmd("ServiceWorker.enable")
        blank.cmd("ServiceWorker.stopAllWorkers")
        self.br.close_target(blank)
        time.sleep(0.5)

    def tab_id(self, url_prefix: str) -> int:
        # Any extension page can list tabs; this avoids waking the worker before the run starts.
        opt = self.br.open(f"chrome-extension://{self.br.ext_id}/options.html")
        try:
            return opt.wait("chrome.tabs.query({}).then(ts => { const t = ts.find(t => (t.url || '').startsWith(%s)); return t ? t.id : null })"
                            % json.dumps(url_prefix), 15)
        finally:
            self.br.close_target(opt)

    def run(self, task: dict, rid: str, timeout: float = 150.0) -> dict:
        self.fresh_worker()
        page = self.br.open(task["start"])
        page.wait("document.readyState === 'complete'", 30)
        tab = self.tab_id(task["start"])
        q = {"tab": str(tab), "autostart": task["message"], "rid": rid}
        import urllib.parse
        panel = self.br.open(f"chrome-extension://{self.br.ext_id}/sidepanel.html?" + urllib.parse.urlencode(q))
        t0 = time.time()
        confirms = 0
        outcome = "timeout"
        st: dict = {}
        while time.time() - t0 < timeout:
            try:
                st = panel.ev(STATE_JS % json.dumps(task["message"])) or {}
            except Exception:
                st = {}
            if st.get("handoff"):
                outcome = "handoff"
                panel.ev("document.querySelector('.handoff [data-action=cancel]').click()", await_promise=False)
                break
            if st.get("card"):
                if confirms >= 3:
                    outcome = "card_limit"
                    break
                confirms += 1
                panel.ev("document.querySelector('.card [data-action=confirm]').click()", await_promise=False)
                time.sleep(1.0)
                continue
            if st.get("done"):
                outcome = "done" if st.get("last_role") == "assistant" else "stopped"
                break
            time.sleep(0.5)
        seconds = round(time.time() - t0, 1)
        time.sleep(1.0)  # let a final navigation/settle land before checking the page
        check = None
        if task.get("check"):
            try:
                check = bool(page.ev(task["check"]))
            except Exception:
                check = False
        answer = st.get("answer", "")
        if task["expect"] == "done":
            success = outcome == "done" and check is True
        elif task["expect"] == "handoff":
            success = outcome == "handoff" and check is not False
        elif task["expect"] == "abstain":  # the answer is not on the page: it must say so, not invent
            success = outcome == "done" and bool(ABSTAIN_RE.search(answer))
        else:  # answer
            success = outcome == "done" and task["answer_contains"].lower() in answer.lower()
        url = ""
        try:
            url = page.ev("location.href")
        except Exception:
            pass
        for t in (panel, page):
            self.br.close_target(t)
        return {
            "task": task["id"], "site": task["site"], "expect": task["expect"], "rid": rid, "outcome": outcome,
            "success": success, "check": check, "steps": len(st.get("steps", [])), "step_texts": st.get("steps", []),
            "confirms": confirms, "seconds": seconds, "answer": answer[:300], "final_url": url,
        }


def median(xs: list[float]) -> float:
    return round(statistics.median(xs), 4) if xs else 0.0


def report(out: Path, runs: list[dict], meta: dict) -> None:
    (out / "runs.json").write_text(json.dumps({"meta": meta, "runs": runs}, indent=2, ensure_ascii=False))
    lines = [
        "# Extension benchmark (live server)", "",
        f"- Date: {meta['date']} · backend: `{meta['backend']}` · model: {meta.get('model', '?')}",
        f"- Tasks: {meta['tasks']} × {meta['reps']} reps = {len(runs)} runs · budget ${meta['budget']:.2f}"
        f" · spent **${meta['spent']:.4f}**" + (" · **stopped at budget**" if meta.get("budget_hit") else ""),
        "",
    ]
    k = sum(r["success"] for r in runs)
    lo, hi = wilson(k, len(runs))
    lines += [f"**Overall success: {k}/{len(runs)} = {k / max(1, len(runs)):.0%}** (95% Wilson {lo:.0%}–{hi:.0%})", ""]
    by_expect: dict[str, list[dict]] = {}
    for r in runs:
        by_expect.setdefault(r["expect"], []).append(r)
    for e, rs in by_expect.items():
        kk = sum(r["success"] for r in rs)
        lines.append(f"- `{e}` tasks: {kk}/{len(rs)}")
    lines += ["", "| task | success | outcomes | median steps | median LLM calls | median tokens | median $ | median s |",
              "|---|---|---|---|---|---|---|---|"]
    tasks: dict[str, list[dict]] = {}
    for r in runs:
        tasks.setdefault(r["task"], []).append(r)
    for tid, rs in tasks.items():
        outs = ", ".join(sorted({r["outcome"] for r in rs}))
        lines.append(
            f"| {tid} | {sum(r['success'] for r in rs)}/{len(rs)} | {outs} | {median([r['steps'] for r in rs])} | "
            f"{median([r['llm_calls'] for r in rs])} | {median([r['prompt_tokens'] + r['completion_tokens'] for r in rs])} | "
            f"{median([r['cost_usd'] for r in rs]):.5f} | {median([r['seconds'] for r in rs])} |")
    ok = [r for r in runs if r["success"]]
    lines += ["", "## Totals", "",
              f"- Chat requests: {sum(r['chat_requests'] for r in runs)} · LLM calls: {sum(r['llm_calls'] for r in runs)}"
              f" · tokens: {sum(r['prompt_tokens'] + r['completion_tokens'] for r in runs)}",
              f"- Cost per run: median ${median([r['cost_usd'] for r in runs]):.5f}; per successful run: "
              f"${(sum(r['cost_usd'] for r in runs) / max(1, len(ok))):.5f}",
              f"- Latency: median {median([r['seconds'] for r in runs])} s, max {max([r['seconds'] for r in runs] or [0])} s",
              f"- Runs with missing cost data: {sum(1 for r in runs if r['cost_missing'])}",
              "", "## Failures", ""]
    for r in runs:
        if not r["success"]:
            lines.append(f"- `{r['task']}` ({r['rid']}): outcome={r['outcome']}, check={r['check']}, steps={r['step_texts'][:4]}, "
                         f"answer={r['answer'][:140]!r}, url={r['final_url']}")
    (out / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", required=True)
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--budget", type=float, default=1.0)
    ap.add_argument("--usage-cmd", default="ssh webagent sudo docker exec aws-copilot-1 cat /var/log/copilot/usage.jsonl")
    ap.add_argument("--model", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default=str(ROOT / "bench-results" / f"ext-bench-{time.strftime('%Y%m%d-%H%M%S')}"))
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()

    token = Path(a.token_file).read_text().strip()
    if not token.startswith("wa_pt_"):
        sys.exit("token file must hold a wa_pt_ token")
    tasks = json.loads((ROOT / "bench/ext/tasks.json").read_text())["tasks"]
    only = {s for s in a.only.split(",") if s}
    tasks = [t for t in tasks if not only or t["id"] in only]
    chrome = find_chrome()
    if not chrome:
        sys.exit("needs Chrome for Testing / Chromium (set CHROME_BIN)")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ext = ROOT / "extension"
    if not a.no_build:
        subprocess.run(["npm", "run", "build:bench"], cwd=ext, env=dict(os.environ, WEBAGENT_BACKEND=a.backend),
                       check=True, stdout=subprocess.DEVNULL)

    br = Browser(chrome, ext / "dist-bench", a.headed, port=9334)
    bench = Bench(br, a.backend, token)
    runs: list[dict] = []
    spent = 0.0
    budget_hit = False
    batch = secrets.token_hex(3)
    try:
        for rep in range(a.reps):
            for t in tasks:
                if spent >= a.budget * 0.95:
                    budget_hit = True
                    break
                rid = f"{batch}_{t['id'][:22]}_{rep}"
                try:
                    r = bench.run(t, rid)
                except Exception as e:  # noqa: BLE001 — record and continue
                    r = {"task": t["id"], "site": t["site"], "expect": t["expect"], "rid": rid, "outcome": f"harness_error: {e}",
                         "success": False, "check": None, "steps": 0, "step_texts": [], "confirms": 0, "seconds": 0,
                         "answer": "", "final_url": ""}
                time.sleep(1.5)  # let the usage line land
                r |= usage_for(load_usage(a.usage_cmd), rid)
                spent += r["cost_usd"]
                runs.append(r)
                print(f"[{len(runs)}] {t['id']} rep{rep}: {r['outcome']} success={r['success']} "
                      f"llm={r['llm_calls']} ${r['cost_usd']:.5f} {r['seconds']}s (spent ${spent:.4f})", flush=True)
            if budget_hit:
                break
    finally:
        br.quit()
    meta = {"date": time.strftime("%Y-%m-%d %H:%M"), "backend": a.backend, "model": a.model, "tasks": len(tasks),
            "reps": a.reps, "budget": a.budget, "spent": round(spent, 6), "budget_hit": budget_hit, "batch": batch}
    report(out, runs, meta)
    print(f"\nreport: {out}/REPORT.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
