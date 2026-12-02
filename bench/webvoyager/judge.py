#!/usr/bin/env python3
"""Judge the answers with WebVoyager's own evaluation prompt (PROTOCOL.md). Costs money; resumable.

SYSTEM_PROMPT, USER_PROMPT, the message layout and the verdict rule are copied verbatim from
https://github.com/MinorJerry/WebVoyager (evaluation/auto_eval.py), Apache License 2.0.

  OPENROUTER_API_KEY=… python3 bench/webvoyager/judge.py DIR [--budget 0.6]
"""
import argparse
import base64
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

JUDGES = ("anthropic/claude-haiku-5.5", "openai/gpt-5.4-mini")

SYSTEM_PROMPT = """As an evaluator, you will be presented with three primary components to assist you in your role:

1. Web Task Instruction: This is a clear and specific directive provided in natural language, detailing the online activity to be carried out. These requirements may include conducting searches, verifying information, comparing prices, checking availability, or any other action relevant to the specified web service (such as Amazon, Apple, ArXiv, BBC News, Booking etc).

2. Result Screenshots: This is a visual representation of the screen showing the result or intermediate state of performing a web task. It serves as visual proof of the actions taken in response to the instruction.

3. Result Response: This is a textual response obtained after the execution of the web task. It serves as textual result in response to the instruction.

-- You DO NOT NEED to interact with web pages or perform actions such as booking flights or conducting searches on websites.
-- You SHOULD NOT make assumptions based on information not presented in the screenshot when comparing it to the instructions.
-- Your primary responsibility is to conduct a thorough assessment of the web task instruction against the outcome depicted in the screenshot and in the response, evaluating whether the actions taken align with the given instructions.
-- NOTE that the instruction may involve more than one task, for example, locating the garage and summarizing the review. Failing to complete either task, such as not providing a summary, should be considered unsuccessful.
-- NOTE that the screenshot is authentic, but the response provided by LLM is generated at the end of web browsing, and there may be discrepancies between the text and the screenshots.
-- Note the difference: 1) Result response may contradict the screenshot, then the content of the screenshot prevails, 2) The content in the Result response is not mentioned on the screenshot, choose to believe the content.

You should elaborate on how you arrived at your final evaluation and then provide a definitive verdict on whether the task has been successfully accomplished, either as 'SUCCESS' or 'NOT SUCCESS'."""
USER_PROMPT = """TASK: <task>
Result Response: <answer>
<num> screenshots at the end: """


def verdict(text: str) -> int | None:
    if "SUCCESS" not in text:
        return None
    return 0 if "NOT SUCCESS" in text else 1


def ask(model: str, task: str, answer: str, shots: list[Path], max_tokens: int = 1000) -> tuple[str, float]:
    user = USER_PROMPT.replace("<task>", task).replace("<answer>", answer).replace("<num>", str(len(shots)))
    imgs = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()}} for p in shots]
    body = {"model": model, "temperature": 0, "seed": 42, "max_tokens": max_tokens, "usage": {"include": True}, "messages": [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": [{"type": "text", "text": user}, *imgs, {"type": "text", "text": "Your verdict:\n"}]}]}
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}", "Content-Type": "application/json"})
    for attempt in range(4):
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=180).read())
            return d["choices"][0]["message"]["content"] or "", float((d.get("usage") or {}).get("cost") or 0)
        except Exception as e:  # noqa: BLE001
            err = e.read().decode()[:300] if hasattr(e, "read") else str(e)
            print("  retry:", model, err, file=sys.stderr)
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{model} failed")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir")
    ap.add_argument("--budget", type=float, default=0.60)
    ap.add_argument("--retry-cut", action="store_true", help="ask again, with room for 3000 tokens, where the reply ended before its verdict")
    a = ap.parse_args()
    out = Path(a.dir)
    runs = json.loads((out / "runs.json").read_text())
    path = out / "judgements.json"
    J: dict = json.loads(path.read_text()) if path.exists() else {}
    spent = sum(v["cost_usd"] for t in J.values() for v in t.values())
    for r in runs:
        if r["outcome"] != "answered" or not r["answer"].strip():
            continue  # no answer: a failure by protocol, not judged
        shots = sorted((out / "shots" / r["id"].replace(" ", "_")).glob("*.png"), key=lambda p: int(p.stem))
        for m in JUDGES:
            prev = J.get(r["id"], {}).get(m)
            if prev and (prev["verdict"] is not None or not a.retry_cut):
                continue
            if spent >= a.budget:
                print("judge budget reached")
                return 1
            text, cost = ask(m, r["message"], r["answer"], shots, 3000 if prev else 1000)
            J.setdefault(r["id"], {})[m] = {"verdict": verdict(text), "text": text, "cost_usd": cost + (prev["cost_usd"] if prev else 0),
                                                  "shots": len(shots), **({"first_text": prev["text"]} if prev else {})}
            spent += cost
            path.write_text(json.dumps(J, indent=1, ensure_ascii=False))
        print(r["id"], {m.split("/")[1]: J[r["id"]][m]["verdict"] for m in JUDGES}, f"spent=${spent:.3f}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
