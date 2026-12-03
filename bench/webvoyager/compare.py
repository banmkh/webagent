#!/usr/bin/env python3
"""Round 2 (PROTOCOL-2.md): the same tasks with the version before and after a change.

  python3 bench/webvoyager/compare.py BEFORE_DIR AFTER_DIR OUT_DIR
"""
import json
import statistics as st
import sys
from math import comb
from pathlib import Path

from judge import JUDGES
from report import kappa, rate

HERE = Path(__file__).resolve().parent


def mcnemar(b: int, c: int) -> float:
    """Exact two-sided p for b tasks gained and c lost."""
    n = b + c
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n) if n else 1.0


def load(d: Path) -> tuple[dict, dict, dict]:
    extra = d / "judgements.extra.json"
    return ({r["id"]: r for r in json.loads((d / "runs.json").read_text())}, json.loads((d / "judgements.json").read_text()),
            json.loads(extra.read_text()) if extra.exists() else {})


def main() -> int:
    before, after, out = (Path(x) for x in sys.argv[1:4])
    ids = [t["id"] for t in json.loads((HERE / "sample2.json").read_text())["tasks"]]
    arms = {"before": load(before), "after": load(after)}
    n = len(ids)

    def ok(arm: str, rule: str, i: str) -> int:
        _, judged, extra = arms[arm]
        v = [(judged.get(i, {}).get(m) or {}).get("verdict") == 1 for m in JUDGES]
        x = (extra.get(i) or {}).get("verdict") == 1
        return int({"both": all(v), "any": any(v), "opus": x, "majority": sum(v) + x >= 2, JUDGES[0]: v[0], JUDGES[1]: v[1]}[rule])

    L = ["# WebVoyager round 2: before and after", "", "Protocol: `bench/webvoyager/PROTOCOL-2.md`. "
         f"{n} tasks; run: before {len(arms['before'][0])}, after {len(arms['after'][0])}.", "",
         "| Success | Before | After | Gained | Lost | McNemar p |", "|---|---|---|---|---|---|"]
    S: dict = {"n": n, "rules": {}}
    names = {"both": "**Both judges (primary)**", JUDGES[0]: f"{JUDGES[0]} alone", JUDGES[1]: f"{JUDGES[1]} alone", "any": "At least one of the two",
             "opus": "Opus 5.5 (supplementary)", "majority": "Majority of the three"}
    for rule, name in names.items():
        a, b = ([ok(arm, rule, i) for i in ids] for arm in arms)
        gained, lost = sum(y > x for x, y in zip(a, b)), sum(y < x for x, y in zip(a, b))
        p = mcnemar(gained, lost)
        S["rules"][rule] = {"before": sum(a), "after": sum(b), "gained": gained, "lost": lost, "p": p}
        L.append(f"| {name} | {rate(sum(a), n)} | {rate(sum(b), n)} | {gained} | {lost} | {p:.3f} |")
    L += ["", "| Per task | Before | After |", "|---|---|---|"]
    for key, label, f in (("seconds", "Median seconds", st.median), ("steps", "Median steps", st.median), ("llm_calls", "Median LLM calls", st.median),
                          ("cost_usd", "Total agent cost ($)", sum)):
        v = [round(f([len(r[key]) if key == "steps" else r[key] for r in arms[arm][0].values()]), 4) for arm in arms]
        S[key] = v
        L.append(f"| {label} | {v[0]} | {v[1]} |")
    S["kappa"] = {}
    for arm in arms:
        pairs = [(j[JUDGES[0]]["verdict"], j[JUDGES[1]]["verdict"]) for j in arms[arm][1].values() if all((j.get(m) or {}).get("verdict") is not None for m in JUDGES)]
        S["kappa"][arm] = kappa([x for x, _ in pairs], [y for _, y in pairs]) if pairs else None
        L += ["", f"Judge agreement, {arm}: κ = {S['kappa'][arm]:.2f} on {len(pairs)} answers." if pairs else f"{arm}: not judged."]
    L += ["", "## Every task", "", "Judges: " + " / ".join(JUDGES) + " / Opus 5.5. S = success, N = not, – = no verdict.", "",
          "| Task | Before | After | Request |", "|---|---|---|---|"]
    for i in ids:
        cell = []
        for arm in arms:
            runs, judged, extra = arms[arm]
            v = [(judged.get(i, {}).get(m) or {}).get("verdict") for m in JUDGES] + [(extra.get(i) or {}).get("verdict")]
            cell.append("/".join({1: "S", 0: "N", None: "–"}[x] for x in v) + f" ({runs.get(i, {}).get('outcome', 'not_run')})")
        msg = " ".join(next(iter(r[i]["message"] for r, _, _ in arms.values() if i in r), "").split())[:150].replace("|", "\\|")
        L.append(f"| {i} | {cell[0]} | {cell[1]} | {msg} |")
    out.mkdir(parents=True, exist_ok=True)
    (out / "REPORT.md").write_text("\n".join(L) + "\n")
    (out / "summary.json").write_text(json.dumps(S, indent=1))
    print("\n".join(L[:26]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
