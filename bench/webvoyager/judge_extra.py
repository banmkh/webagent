#!/usr/bin/env python3
"""Supplementary judge (PROTOCOL.md, "Deviations" 2): Claude Opus 5.5 through headless Claude Code.

Same prompt, message layout, screenshots and verdict rule as judge.py. Every answer is a new process with no tools, no
project files, no memory and no earlier verdicts. Writes judgements.extra.json and extra.json; never touches the primary
result. Uses the owner's Claude subscription, not OpenRouter. Resumable; prints no verdict per task, so that the human
labels can still be given blind.

  python3 bench/webvoyager/judge_extra.py DIR [--limit N] [--workers 3]
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from judge import JUDGES, SYSTEM_PROMPT, USER_PROMPT, verdict
from report import kappa, rate

MODEL = "claude-opus-5-5"


def ask(task: str, answer: str, shots: list[Path]) -> dict:
    user = USER_PROMPT.replace("<task>", task).replace("<answer>", answer).replace("<num>", str(len(shots)))
    imgs = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(p.read_bytes()).decode()}} for p in shots]
    msg = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": user}, *imgs, {"type": "text", "text": "Your verdict:\n"}]}}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "OPENROUTER"))}
    with tempfile.TemporaryDirectory() as cwd:
        p = subprocess.run(["claude", "-p", "--model", MODEL, "--system-prompt", SYSTEM_PROMPT, "--tools", "", "--safe-mode", "--strict-mcp-config",
                            "--no-session-persistence", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"],
                           input=json.dumps(msg) + "\n", capture_output=True, text=True, timeout=400, cwd=cwd, env=env)
    events = [json.loads(x) for x in p.stdout.splitlines() if x.startswith("{")]
    init = next((e for e in events if e.get("subtype") == "init"), {})
    res = next((e for e in events if e.get("type") == "result"), None)
    if p.returncode or not res or res.get("is_error"):
        raise RuntimeError((str((res or {}).get("result")) + p.stderr)[:300])
    return {"text": res["result"], "models": sorted(res.get("modelUsage") or {}), "tools": init.get("tools"), "cli": init.get("claude_code_version")}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    out = Path(a.dir)
    runs = [r for r in json.loads((out / "runs.json").read_text()) if r["outcome"] == "answered" and r["answer"].strip()]
    path = out / "judgements.extra.json"
    E: dict = json.loads(path.read_text()) if path.exists() else {}
    todo = [r for r in runs if r["id"] not in E][: a.limit or None]

    def one(r: dict) -> tuple[str, dict]:
        shots = sorted((out / "shots" / r["id"].replace(" ", "_")).glob("*.png"), key=lambda p: int(p.stem))
        d = ask(r["message"], r["answer"], shots)
        return r["id"], {"verdict": verdict(d["text"]), "shots": len(shots), **d}

    failed = 0
    with ThreadPoolExecutor(a.workers) as ex:
        for f in as_completed([ex.submit(one, r) for r in todo]):
            try:
                tid, d = f.result()
            except Exception as e:  # noqa: BLE001
                failed += 1
                print("failed:", str(e)[:300], file=sys.stderr, flush=True)
                continue
            E[tid] = d
            path.write_text(json.dumps(E, indent=1, ensure_ascii=False))
            print(f"{len(E)}/{len(runs)} {tid}: shots={d['shots']} models={d['models']} tools={d['tools']} verdict={'yes' if d['verdict'] is not None else 'MISSING'}", flush=True)
    if failed or len(E) < len(runs):
        print(f"incomplete: {len(E)}/{len(runs)}, {failed} failed")
        return 1

    if not (out / "judgements.json").exists():
        return 0  # compare.py summarises
    J = json.loads((out / "judgements.json").read_text())
    n = len(json.loads((Path(__file__).parent / "sample.json").read_text())["tasks"])
    ids = [r["id"] for r in runs if E[r["id"]]["verdict"] is not None]
    x = [E[i]["verdict"] for i in ids]
    S = {"model": MODEL, "judged": len(ids), "missing": len(runs) - len(ids), "success": sum(x), "rate": rate(sum(x), n), "pairs": {}}
    cols = {m: [J[i][m]["verdict"] for i in ids] for m in JUDGES}
    cols["both"] = [int(all(J[i][m]["verdict"] == 1 for m in JUDGES)) for i in ids]
    for m, y in cols.items():
        p = [(u, v) for u, v in zip(x, y) if v is not None]
        S["pairs"][m] = {"n": len(p), "agreement": sum(u == v for u, v in p) / len(p), "kappa": kappa([u for u, _ in p], [v for _, v in p]),
                         "both_success": sum(u == v == 1 for u, v in p), "only_extra": sum(u > v for u, v in p), "only_other": sum(u < v for u, v in p)}
    maj = sum((E[i]["verdict"] or 0) + sum(J[i][m]["verdict"] == 1 for m in JUDGES) >= 2 for i in E)
    S["majority_of_three"] = rate(maj, n)
    (out / "extra.json").write_text(json.dumps(S, indent=1, ensure_ascii=False))
    print(json.dumps(S, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
