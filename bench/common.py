"""Shared plumbing for the per-component benchmarks.

- `Budget`   one process-wide spend cap (USD) fed by OpenRouter's billed `usage.cost`; every metered
             call checks it BEFORE running, so a sweep stops cleanly instead of overspending.
- `metered`  run one coroutine inside a fresh `llm` usage scope and return (result, Meter).
- `models()` the model sweep (BENCH_MODELS="id:thinking,id:thinking").
- stats      Wilson score interval, exact McNemar test, macro-F1, percentiles.
- `Run`      writes `<part>.items.jsonl` (one row per item x method x model) and `<part>.json`.

Nothing here reads or prints the API key; it is only ever read by `copilot.llm` from the env.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import re
import statistics
import sys
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copilot import llm  # noqa: E402

DATA = ROOT / "bench" / "data"
DEFAULT_MODELS = "deepseek/deepseek-v4.1-flash:off,qwen/qwen3.6-flash:off,z-ai/glm-5.3-flash:auto"


# ── models / budget ──────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Model:
    id: str
    thinking: str = "auto"

    @property
    def tag(self) -> str:
        return self.id.split("/")[-1]


def models() -> list[Model]:
    out = []
    for item in os.environ.get("BENCH_MODELS", DEFAULT_MODELS).split(","):
        item = item.strip()
        if item:
            mid, _, th = item.partition(":")
            out.append(Model(mid, th or "auto"))
    return out


def use_model(m: Model) -> None:
    """The product code reads its model and reasoning switch from the env at call time."""
    os.environ["COPILOT_MODEL"] = m.id
    os.environ["CLASSIFY_MODEL"] = m.id
    os.environ["COPILOT_LLM_THINKING"] = m.thinking


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    """One cap for the WHOLE run: every part is its own process, so the running total lives in
    `<BENCH_OUT>/_spent.json` and each process starts from it."""

    def __init__(self, cap_usd: float, ledger: Path) -> None:
        self.cap = cap_usd
        self.ledger = ledger
        self.spent = 0.0  # this process
        self.calls = 0
        try:
            self.base = float(json.loads(ledger.read_text())["spent_usd"])
        except (OSError, ValueError, KeyError):
            self.base = 0.0

    @property
    def total(self) -> float:
        return self.base + self.spent

    def check(self) -> None:
        if self.total >= self.cap:
            raise BudgetExceeded(f"budget ${self.cap:.2f} reached (run total ${self.total:.4f})")

    def add(self, cost: float, calls: int) -> None:
        self.spent += cost
        self.calls += calls
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text(json.dumps({"spent_usd": round(self.total, 8), "cap_usd": self.cap}))


def out_dir() -> Path:
    return Path(os.environ.get("BENCH_OUT", ROOT / "bench" / "results" / time.strftime("%Y-%m-%d")))


BUDGET = Budget(float(os.environ.get("BENCH_BUDGET_USD", "0.50")), out_dir() / "_spent.json")


@dataclass
class Meter:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    error: str = ""


async def metered(fn: Callable[[], Awaitable[Any]]) -> tuple[Any, Meter]:
    """Run `fn` in its own usage scope. Exceptions are captured (type name only) so one failing
    item never aborts a sweep; BudgetExceeded is re-raised."""
    BUDGET.check()
    token = llm.start_usage()
    t0 = time.perf_counter()
    result, err = None, ""
    try:
        result = await fn()
    except BudgetExceeded:
        raise
    except Exception as exc:  # the type only: messages can embed prompt text
        err = type(exc).__name__
    finally:
        u = llm.current_usage()
        llm.end_usage(token)
    m = Meter(u.llm_calls, u.prompt_tokens, u.completion_tokens, u.cost_usd, time.perf_counter() - t0, err)
    BUDGET.add(m.cost_usd, m.calls)
    return result, m


async def gather_limited(items: list[Any], fn: Callable[[Any], Awaitable[Any]], conc: int = 4) -> list[Any]:
    sem = asyncio.Semaphore(conc)

    async def one(x: Any) -> Any:
        async with sem:
            return await fn(x)

    return await asyncio.gather(*(one(x) for x in items))


# ── text helpers ─────────────────────────────────────────────────────────────────────────────


def fold(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")


def words(s: str) -> list[str]:
    return re.findall(r"[0-9a-z]+", fold(s.lower()))


STOP = set(
    "a an the to of and or for in on at is are be by with your you my me i it this that please "
    "va cua cho toi ban la mot cac nhung de vao ra thi neu khi duoc co khong nay do tu voi tren "
    "giup minh hay nao gi".split()
)


def content_words(s: str) -> set[str]:
    return {w for w in words(s) if w not in STOP and len(w) > 1}


# ── stats ────────────────────────────────────────────────────────────────────────────────────


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def mcnemar(a: list[bool], b: list[bool]) -> dict[str, float]:
    """Exact two-sided McNemar on paired outcomes (same items, two methods)."""
    only_a = sum(x and not y for x, y in zip(a, b))
    only_b = sum(y and not x for x, y in zip(a, b))
    n = only_a + only_b
    if n == 0:
        return {"only_a": 0, "only_b": 0, "p": 1.0}
    k = min(only_a, only_b)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n * 2
    return {"only_a": only_a, "only_b": only_b, "p": min(1.0, p)}


def macro_f1(gold: list[str], pred: list[str]) -> float:
    labels = sorted(set(gold))
    f1s = []
    for lab in labels:
        tp = sum(g == lab and p == lab for g, p in zip(gold, pred))
        fp = sum(g != lab and p == lab for g, p in zip(gold, pred))
        fn = sum(g == lab and p != lab for g, p in zip(gold, pred))
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return sum(f1s) / len(f1s) if f1s else 0.0


def pct(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    i = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return xs[i]


def rate(flags: list[bool]) -> dict[str, float]:
    k, n = sum(flags), len(flags)
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": k / n if n else 0.0, "ci_lo": lo, "ci_hi": hi}


def cost_block(meters: list[Meter]) -> dict[str, float]:
    costs = [m.cost_usd for m in meters]
    lat = [m.latency_s for m in meters]
    calls = sum(m.calls for m in meters)
    return {
        "requests": len(meters),
        "llm_calls": calls,
        "cost_total_usd": round(sum(costs), 6),
        "cost_per_request_usd": round(statistics.mean(costs), 7) if costs else 0.0,
        "cost_p95_usd": round(pct(costs, 0.95), 7),
        "prompt_tokens_mean": round(statistics.mean([m.prompt_tokens for m in meters]), 1) if meters else 0,
        "completion_tokens_mean": round(statistics.mean([m.completion_tokens for m in meters]), 1) if meters else 0,
        "latency_p50_s": round(pct(lat, 0.5), 3),
        "latency_p95_s": round(pct(lat, 0.95), 3),
        "errors": sum(1 for m in meters if m.error),
    }


# ── results ──────────────────────────────────────────────────────────────────────────────────


@dataclass
class Run:
    part: str
    out_dir: Path
    rows: list[dict[str, Any]] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def row(self, **kw: Any) -> None:
        meter = kw.pop("meter", None)
        if isinstance(meter, Meter):
            kw["meter"] = asdict(meter)
        self.rows.append(kw)

    def save(self) -> Path:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        with open(self.out_dir / f"{self.part}.items.jsonl", "w", encoding="utf-8") as f:
            for r in self.rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        self.summary.setdefault("part", self.part)
        self.summary["spent_usd_process"] = round(BUDGET.spent, 6)
        path = self.out_dir / f"{self.part}.json"
        path.write_text(json.dumps(self.summary, ensure_ascii=False, indent=2), encoding="utf-8")
        return path


def limit(xs: list) -> list:
    """BENCH_LIMIT=N keeps the first N items (smoke tests)."""
    n = os.environ.get("BENCH_LIMIT")
    return xs[: int(n)] if n else xs


def load_json(name: str) -> Any:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


@contextlib.contextmanager
def env(**kw: str):
    old = {k: os.environ.get(k) for k in kw}
    os.environ.update(kw)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def method_summary(meters: list[Meter], **metrics: Any) -> dict[str, Any]:
    return {**metrics, "cost": cost_block(meters)} if meters else {**metrics}
