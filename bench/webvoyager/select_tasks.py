#!/usr/bin/env python3
"""Draw the frozen WebVoyager sample (see PROTOCOL.md). Deterministic: same inputs, same sample.

  python3 bench/webvoyager/select_tasks.py          # writes sample.json and pilot.json
  python3 bench/webvoyager/select_tasks.py --check  # fails if sample.json is not what this draws
"""
import datetime as dt
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 20261203
PER_SITE = 4
PILOT_SITES = ("ArXiv", "Huggingface", "Coursera", "Booking")
# Blocked an ordinary automated visit to the start page on 2026-12-03, before any agent run.
EXCLUDED_SITES = {
    "Allrecipes": "access-denied page",
    "Cambridge Dictionary": "Cloudflare security check",
    "Google Search": "Google 'unusual traffic' page",
}
# Bookings cannot be searched for past days, so their dates move forward; nothing else is edited.
DATED_SITES = ("Booking", "Google Flights")
MONTHS = "January February March April May June July August September October November December".split()
MON = {m[:3].lower(): i + 1 for i, m in enumerate(MONTHS)}
TODAY, LEAD_DAYS = dt.date(2026, 12, 3), 14
_DATE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)\.?(\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s?[-–]\s?\d{1,2})?)?(,?\s+(20\d\d))?\b")


def shift_dates(text: str) -> str:
    """Move every date so the earliest one is the next occurrence at least LEAD_DAYS ahead."""
    found = [m for m in _DATE.finditer(text) if m.group(3) or m.group(5)]
    if not found:
        return text
    first = found[0]
    month, day = MON[first.group(1)[:3].lower()], int(first.group(3) or 1)
    year = TODAY.year
    while dt.date(year, month, min(day, 28)) < TODAY + dt.timedelta(days=LEAD_DAYS):
        year += 1
    old = next((int(m.group(5)) for m in found if m.group(5)), None)
    out, pos, prev, y = [], 0, month, year
    for m in found:
        mon = MON[m.group(1)[:3].lower()]
        if mon < prev:  # December → January
            y += 1
        prev = mon
        here = m.group(0)
        if m.group(5):
            here = here.replace(m.group(5), str(year + int(m.group(5)) - old))
        elif old is None:
            here += f", {y}"
        out += [text[pos:m.start()], here]
        pos = m.end()
    return "".join(out) + text[pos:]


def draw(skip: int = 0) -> tuple[list[dict], list[dict]]:
    tasks = [json.loads(x) for x in (HERE / "data/WebVoyager_data.jsonl").read_text().splitlines() if x.strip()]
    ref = json.loads((HERE / "data/reference_answer.json").read_text())
    sample, pilot = [], []
    for site in sorted({t["web_name"] for t in tasks} - set(EXCLUDED_SITES)):
        pool = sorted((t for t in tasks if t["web_name"] == site), key=lambda t: int(t["id"].split("--")[1]))
        order = random.Random(f"{SEED}:{site}").sample(pool, len(pool))
        for i, t in enumerate(order[skip: skip + PER_SITE + (site in PILOT_SITES and not skip)]):
            q = shift_dates(t["ques"]) if site in DATED_SITES else t["ques"]
            a = next((x for x in ref[site]["answers"] if x["id"] == int(t["id"].split("--")[1])), {})
            row = {"id": t["id"], "site": site, "start": t["web"], "message": q, "original": t["ques"],
                   "date_shifted": q != t["ques"], "ref_type": a.get("type", ""), "ref_answer": a.get("ans", "")}
            (sample if i < PER_SITE else pilot).append(row)
    return sample, pilot


def main() -> int:
    sample, pilot = draw()
    body = {"seed": SEED, "per_site": PER_SITE, "excluded_sites": EXCLUDED_SITES, "tasks": sample}
    # Round 2 (PROTOCOL-2.md): the next 4 tasks per site of the same shuffle. The 5th was the pilot's.
    body2 = {**body, "tasks": draw(PER_SITE + 1)[0]}
    if "--check" in sys.argv:
        same = json.loads((HERE / "sample.json").read_text()) == body and json.loads((HERE / "sample2.json").read_text()) == body2
        print("sample matches" if same else "SAMPLE DIFFERS")
        return 0 if same else 1
    (HERE / "sample.json").write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n")
    (HERE / "sample2.json").write_text(json.dumps(body2, indent=1, ensure_ascii=False) + "\n")
    (HERE / "pilot.json").write_text(json.dumps({"tasks": pilot}, indent=1, ensure_ascii=False) + "\n")
    print(len(sample), "tasks,", len(pilot), "pilot")
    return 0


if __name__ == "__main__":
    sys.exit(main())
