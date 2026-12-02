#!/usr/bin/env python3
"""Summarise a WebVoyager run (runs.json + judgements.json, optional human.json) → summary.json, REPORT.md."""
import json
import math
import statistics as st
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if not n:
        return 0.0, 0.0
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - h) / d), min(1.0, (c + h) / d)


def kappa(a: list[int], b: list[int]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(v) / n) * (b.count(v) / n) for v in (0, 1))
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def rate(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {k / n:.1%} [{lo:.0%}–{hi:.0%}]" if n else "0/0"


def main() -> int:
    out = Path(sys.argv[1])
    tasks = {t["id"]: t for t in json.loads((HERE / "sample.json").read_text())["tasks"]}
    runs = {r["id"]: r for r in json.loads((out / "runs.json").read_text())}
    J = json.loads((out / "judgements.json").read_text())
    human = json.loads((out / "human.json").read_text()) if (out / "human.json").exists() else {}
    judges = sorted({m for v in J.values() for m in v})
    rows = []
    for tid, t in tasks.items():
        r = runs.get(tid) or {"outcome": "not_run", "answer": "", "steps": [], "seconds": 0, "cost_usd": 0, "llm_calls": 0, "confirms": 0,
                              "continued": False, "first_outcome": "not_run", "chat_requests": 0, "attempts": 0}
        v = {m: (J.get(tid, {}).get(m) or {}).get("verdict") for m in judges}
        both = all(v[m] == 1 for m in judges) if tid in J else False
        rows.append({**t, **{k: r[k] for k in ("outcome", "first_outcome", "answer", "steps", "seconds", "cost_usd", "llm_calls", "confirms",
                                               "continued", "chat_requests", "attempts")}, "verdicts": v, "judged": tid in J, "success": both,
                     "human": human.get(tid)})
    n = len(rows)
    ok = [r for r in rows if r["success"]]
    L = ["# WebVoyager sample: results", "", f"Protocol: `bench/webvoyager/PROTOCOL.md`. Tasks: {n} (run: {len(runs)}).", "",
         "## Success", "", "| Measure | Result [95% Wilson] |", "|---|---|",
         f"| **Primary: both judges say SUCCESS** | **{rate(len(ok), n)}** |"]
    for m in judges:
        L.append(f"| {m} alone | {rate(sum(r['verdicts'][m] == 1 for r in rows), n)} |")
    L.append(f"| At least one judge | {rate(sum(any(x == 1 for x in r['verdicts'].values()) for r in rows), n)} |")
    L.append(f"| Primary, without the one \"continue\" | {rate(sum(r['success'] and not r['continued'] for r in rows), n)} |")
    both = [r for r in rows if r["judged"] and all(x is not None for x in r["verdicts"].values())]
    agree = None
    if len(judges) == 2 and both:
        a, b = ([r["verdicts"][m] for r in both] for m in judges)
        agree = {"n": len(both), "agreement": sum(x == y for x, y in zip(a, b)) / len(both), "kappa": kappa(a, b)}
        L += ["", f"Judge agreement on {agree['n']} judged answers: {agree['agreement']:.0%}, Cohen's κ = {agree['kappa']:.2f}."]
    hum = [r for r in rows if r["human"] in (0, 1)]
    hsum = None
    if hum:
        hsum = {"n": len(hum), "success": sum(r["human"] for r in hum), "agreement": sum(r["human"] == int(r["success"]) for r in hum) / len(hum),
                "kappa": kappa([r["human"] for r in hum], [int(r["success"]) for r in hum])}
        L += ["", f"Human labels: {rate(hsum['success'], hsum['n'])}; agreement with the primary result {hsum['agreement']:.0%}, κ = {hsum['kappa']:.2f}."]
    L += ["", "## By site", "", "| Site | Success | Outcomes | Median steps | Median s |", "|---|---|---|---|---|"]
    sites = {}
    for s in sorted({r["site"] for r in rows}):
        rs = [r for r in rows if r["site"] == s]
        sites[s] = sum(r["success"] for r in rs)
        L.append(f"| {s} | {sites[s]}/{len(rs)} | {', '.join(f'{k} {v}' for k, v in Counter(r['outcome'] for r in rs).most_common())} | "
                 f"{st.median(len(r['steps']) for r in rs):g} | {st.median(r['seconds'] for r in rs):.0f} |")
    L += ["", "## By reference type", ""]
    for k in ("golden", "possible"):
        rs = [r for r in rows if r["ref_type"] == k]
        L.append(f"- `{k}`: {rate(sum(r['success'] for r in rs), len(rs))}")
    cost, secs, steps = [r["cost_usd"] for r in rows], [r["seconds"] for r in rows], [len(r["steps"]) for r in rows]
    jc = sum(v["cost_usd"] for t in J.values() for v in t.values())
    L += ["", "## Cost and time", "",
          f"- Agent: ${sum(cost):.3f} in total, median ${st.median(cost):.4f} per task, ${sum(cost) / max(1, len(ok)):.4f} per success. Judges: ${jc:.3f}.",
          f"- Time per task: median {st.median(secs):.0f} s, max {max(secs):.0f} s. Steps: median {st.median(steps):g}, max {max(steps)}. "
          f"LLM calls: median {st.median(r['llm_calls'] for r in rows):g}.",
          f"- Continued once: {sum(r['continued'] for r in rows)} tasks. Confirm cards accepted: {sum(r['confirms'] for r in rows)}. "
          f"Runs repeated before the first step: {sum(r['attempts'] > 1 for r in rows)}.",
          "", "## Every task", "", "| Task | Outcome | Judges | Steps | Task text | Answer |", "|---|---|---|---|---|---|"]
    cell = lambda s, n: " ".join(s.split())[:n].replace("|", "\\|")  # noqa: E731
    for r in rows:
        v = "/".join({1: "S", 0: "N", None: "–"}[r["verdicts"][m]] for m in judges)
        L.append(f"| {r['id']} | {r['outcome']} | {v} | {len(r['steps'])} | {cell(r['message'], 160)} | {cell(r['answer'], 200)} |")
    (out / "REPORT.md").write_text("\n".join(L) + "\n")
    (out / "summary.json").write_text(json.dumps({
        "n": n, "success": len(ok), "ci": wilson(len(ok), n), "judges": {m: sum(r["verdicts"][m] == 1 for r in rows) for m in judges},
        "agreement": agree, "human": hsum, "sites": sites, "agent_cost": sum(cost), "judge_cost": jc,
        "outcomes": Counter(r["outcome"] for r in rows), "success_ids": [r["id"] for r in ok]}, indent=1, ensure_ascii=False))
    print("\n".join(L[:60]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
