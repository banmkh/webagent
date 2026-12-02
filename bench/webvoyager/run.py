#!/usr/bin/env python3
"""Run WebAgent on the frozen WebVoyager sample (PROTOCOL.md). Costs money; resumable.

  python3 bench/webvoyager/run.py --backend https://host --token-file F --out DIR [--tasks pilot.json] [--budget 0.6]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from ext_e2e import Browser, find_chrome  # noqa: E402

MAX_CARDS, MAX_SHOTS, TURN_SECONDS, RETRIES = 8, 5, 240, 2
STEP_LIMIT = re.compile(r"step limit|limit of \d+ steps|reached the limit|giới hạn \d+ bước", re.I)

STATE_JS = """(() => {
  const MSG = %s;
  const ts = [...document.querySelectorAll('.turn')];
  const idx = ts.map(t => t.dataset.role === 'user' && t.querySelector('.turn-text').textContent === MSG).lastIndexOf(true);
  const after = idx >= 0 ? ts.slice(idx + 1) : [];
  const last = after.at(-1);
  const text = t => t.querySelector('.turn-text')?.textContent ?? t.textContent;
  const card = document.querySelector('.card');
  return {
    done: !!last && ['assistant', 'system'].includes(last.dataset.role) && !document.querySelector('[data-action=stop]')
          && !card && !document.querySelector('.handoff'),
    card: !!card, l3: !!card && card.classList.contains('card-l3'), handoff: !!document.querySelector('.handoff'),
    steps: after.filter(t => t.dataset.role === 'step').map(text),
    last_role: last ? last.dataset.role : '', answer: last ? text(last) : '',
  };
})()"""


class Runner:
    def __init__(self, br: Browser, backend: str, token: str, out: Path):
        self.br, self.backend, self.token, self.out = br, backend, token, out

    def fresh(self) -> None:
        sw = self.br.sw()
        auth = {"token": self.token, "kind": "account", "username": "bench"}
        sw.ev("chrome.storage.session.clear().then(() => chrome.storage.local.set(%s))"
              % json.dumps({"auth": auth, "backend": self.backend}))
        sw.close()
        blank = self.br.open("about:blank")
        blank.cmd("Network.enable")
        blank.cmd("Network.clearBrowserCookies")
        blank.cmd("ServiceWorker.enable")
        blank.cmd("ServiceWorker.stopAllWorkers")
        self.br.close_target(blank)
        time.sleep(0.5)

    def tab_id(self, url: str) -> int:
        opt = self.br.open(f"chrome-extension://{self.br.ext_id}/options.html")
        try:
            return opt.wait("chrome.tabs.query({}).then(ts => { const t = ts.find(t => t.url === %s); return t ? t.id : null })"
                            % json.dumps(url), 15)
        finally:
            self.br.close_target(opt)

    def turn(self, page, panel, message: str, r: dict, shots: list[bytes]) -> str:
        """Drive one message to its end. Returns the outcome; appends steps and the answer to r."""
        t0, seen = time.time(), -1
        st: dict = {}

        def shot() -> None:
            try:
                shots.append(base64.b64decode(page.cmd("Page.captureScreenshot", {"format": "png"})["data"]))
                del shots[:-MAX_SHOTS]
            except Exception:
                pass

        outcome = "timeout"
        while time.time() - t0 < TURN_SECONDS:
            try:
                st = panel.ev(STATE_JS % json.dumps(message)) or {}
            except Exception:
                st = {}
            n = len(st.get("steps", []))
            if n != seen and not st.get("done"):
                seen = n
                shot()
            if st.get("handoff"):
                outcome = "handoff"
                break
            if st.get("card"):
                if st.get("l3") or r["confirms"] >= MAX_CARDS:
                    outcome = "l3_card" if st.get("l3") else "card_limit"
                    break
                r["confirms"] += 1
                panel.ev("document.querySelector('.card [data-action=confirm]').click()", await_promise=False)
                time.sleep(1.0)
                continue
            if st.get("done"):
                outcome = "answered" if st["last_role"] == "assistant" else "stopped"
                break
            time.sleep(0.5)
        time.sleep(1.5)
        shot()
        r["steps"] += st.get("steps", [])
        r["answer"] = st.get("answer", "")
        r["seconds"] = round(r["seconds"] + time.time() - t0 - 1.5, 1)
        return outcome

    def run(self, task: dict, rid: str) -> dict:
        r = {"id": task["id"], "site": task["site"], "rid": rid, "message": task["message"], "steps": [], "confirms": 0,
             "seconds": 0.0, "answer": "", "continued": False, "first_answer": "", "final_url": ""}
        self.fresh()
        page = self.br.open(task["start"])
        page.wait("document.readyState === 'complete' || (document.readyState === 'interactive' && performance.now() > 15000)", 40)
        time.sleep(3)
        # The user sees the page next to the panel; here the panel is another tab, so keep the page awake.
        page.cmd("Emulation.setFocusEmulationEnabled", {"enabled": True})
        tab = self.tab_id(page.ev("location.href"))
        q = {"tab": str(tab), "autostart": task["message"], "rid": rid}
        panel = self.br.open(f"chrome-extension://{self.br.ext_id}/sidepanel.html?" + urllib.parse.urlencode(q))
        shots: list[bytes] = []
        # In use the page is visible beside the panel. Two tabs here, so the page goes in front: a hidden
        # tab is throttled and cannot be captured. The panel works from the background.
        time.sleep(0.5)
        page.cmd("Page.bringToFront")
        try:
            outcome = self.turn(page, panel, task["message"], r, shots)
            r["first_outcome"], r["first_answer"], r["first_steps"] = outcome, r["answer"], len(r["steps"])
            if STEP_LIMIT.search(r["answer"]):
                r["first_outcome"] = "step_limit"
                r["continued"] = True
                panel.ev("(() => { const t = document.querySelector('textarea[name=message]'); t.value = 'continue';"
                         " t.dispatchEvent(new Event('input', {bubbles: true}));"
                         " t.closest('form').requestSubmit() })()", await_promise=False)
                time.sleep(1.0)
                outcome = self.turn(page, panel, "continue", r, shots)
                if STEP_LIMIT.search(r["answer"]):
                    outcome = "step_limit"
            r["outcome"] = outcome
            r["final_url"] = page.ev("location.href")
        finally:
            d = self.out / "shots" / task["id"].replace(" ", "_")
            d.mkdir(parents=True, exist_ok=True)
            for old in d.glob("*.png"):
                old.unlink()
            for i, b in enumerate(shots):
                (d / f"{i + 1}.png").write_bytes(b)
            r["shots"] = len(shots)
            for t in (panel, page):
                self.br.close_target(t)
        return r


def usage(cmd: str) -> list[dict]:
    """Every extension usage line of the server so far (counts and cost only)."""
    rows = []
    for line in subprocess.run(shlex.split(cmd), capture_output=True, text=True, timeout=90).stdout.splitlines():
        try:
            x = json.loads(line)
        except ValueError:
            continue
        if x.get("event") == "llm_usage" and str(x.get("correlation_id", "")).startswith("ext-"):
            rows.append(x)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", required=True)
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tasks", default="sample.json")
    ap.add_argument("--budget", type=float, default=0.60)
    ap.add_argument("--usage-cmd", default="ssh webagent sudo docker exec aws-copilot-1 cat /var/log/copilot/usage.jsonl")
    ap.add_argument("--no-build", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tasks = json.loads((HERE / a.tasks).read_text())["tasks"]
    path = out / "runs.json"
    runs: list[dict] = json.loads(path.read_text()) if path.exists() else []
    done = {r["id"] for r in runs}

    ext, origins = ROOT / "extension", ROOT / "bench/origins.json"
    if not a.no_build:
        keep = origins.read_text()
        try:
            d = json.loads(keep)
            d["origins"] = sorted({*d["origins"], *("{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(t["start"])) for t in tasks)})
            origins.write_text(json.dumps(d))
            subprocess.run(["npm", "run", "build:bench"], cwd=ext, env=dict(os.environ, WEBAGENT_BACKEND=a.backend), check=True, stdout=subprocess.DEVNULL)
        finally:
            origins.write_text(keep)
    token = Path(a.token_file).read_text().strip()
    br = Browser(find_chrome(), ext / "dist-bench", False, port=9337)
    spent = sum(r["cost_usd"] for r in runs)
    try:
        for t in tasks:
            if t["id"] in done:
                continue
            if spent >= a.budget:
                print("budget reached", flush=True)
                break
            before = {x["correlation_id"] for x in usage(a.usage_cmd)}
            for attempt in range(RETRIES + 1):
                rid = f"wv_{secrets.token_hex(3)}_{re.sub('[^A-Za-z0-9]+', '', t['id'])}"
                try:
                    r = Runner(br, a.backend, token, out).run(t, rid)
                    break
                except Exception as e:  # noqa: BLE001
                    r = {"id": t["id"], "site": t["site"], "rid": rid, "message": t["message"], "steps": [], "confirms": 0, "seconds": 0,
                         "answer": "", "first_answer": "", "first_outcome": "harness_error", "continued": False, "final_url": "",
                         "outcome": "harness_error", "error": str(e)[:300], "shots": 0}
                    started = [x for x in usage(a.usage_cmd) if x["correlation_id"] not in before]
                    if started:  # the agent had begun: no repeat
                        break
                    br.quit()
                    br = Browser(find_chrome(), ext / "dist-bench", False, port=9337)
            r["attempts"] = attempt + 1
            time.sleep(1.5)
            # One task runs at a time and the account is the benchmark's own: new lines are this task's.
            mine = [x for x in usage(a.usage_cmd) if x["correlation_id"] not in before
                    and (x["correlation_id"].startswith(f"ext-{rid}-s") or r["continued"])]
            r |= {"chat_requests": len(mine), "llm_calls": sum(x.get("llm_calls", 0) for x in mine),
                  "tokens": sum(x.get("prompt_tokens", 0) + x.get("completion_tokens", 0) for x in mine),
                  "cost_usd": round(sum(x.get("cost_usd", 0.0) for x in mine), 6)}
            spent += r["cost_usd"]
            runs.append(r)
            path.write_text(json.dumps(runs, indent=1, ensure_ascii=False))
            print(f"[{len(runs)}/{len(tasks)}] {t['id']}: {r['outcome']}{' (continued)' if r['continued'] else ''} steps={len(r['steps'])} "
                  f"${r['cost_usd']:.4f} {r['seconds']}s spent=${spent:.3f} | {r['answer'][:110]!r}", flush=True)
    finally:
        br.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
