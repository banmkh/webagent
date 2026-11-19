"""scripts/ui_bench.py: the usage-log table and the budget-guarded API baseline (fake HTTP)."""

import importlib.util
import json
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ui_bench.py"
if not _SCRIPT.exists():  # the Docker builder stage does not COPY scripts/
    pytest.skip("scripts/ui_bench.py not present", allow_module_level=True)

_SPEC = importlib.util.spec_from_file_location("ui_bench", _SCRIPT)
bench = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bench)


def line(cid, calls, prompt, completion, *, guide=False, mode="ui", step=1):
    return json.dumps({
        "event": "llm_usage", "correlation_id": cid, "llm_calls": calls, "prompt_tokens": prompt,
        "completion_tokens": completion, "usage_missing": 0, "mode": mode, "ui_step": step,
        "guide": guide, "status": "execute", "tool": "ui_click",
    })


def test_table_groups_and_labels(tmp_path):
    log = tmp_path / "usage.jsonl"
    log.write_text("\n".join([
        line("ui-aaaa-s0", 1, 1000, 50),
        line("ui-aaaa-s1", 1, 1200, 20),
        line("ui-bbbb-s0", 1, 900, 40, guide=True),
        "not json",
        json.dumps({"event": "other"}),
        line("ui-cccc-s0", 1, 1100, 60),
        line("ui-cccc-s1", 1, 1300, 30),
        line("ui-cccc-s2", 1, 1500, 10),
        line("api-dddd-s0", 2, 500, 25, mode="api"),
        line("weird-id", 9, 9, 9),
    ]) + "\n")
    rows = bench.load_usage(str(log))
    assert len(rows) == 8  # junk and non-usage lines are skipped
    loops = bench.group_loops(rows)
    assert [(l["mode"], l["llm_calls"], l["steps"]) for l in loops] == [("ui", 2, 2), ("ui", 1, 1), ("ui", 3, 3), ("api", 2, 1)]

    table = bench.build_table(rows, ["C", "C", "D", "C"]).splitlines()
    assert table[0] == "| task | mode | guide | runs | median llm_calls | median prompt_tokens | median completion_tokens | median steps |"
    body = "\n".join(table[2:])
    assert "| C | api | no | 1 | 2 | 500 | 25 | 1 |" in body       # fourth loop is the api loop, labelled C
    assert "| C | ui | no | 1 | 2 | 2200 | 70 | 2 |" in body       # first loop, guide off
    assert "| C | ui | yes | 1 | 1 | 900 | 40 | 1 |" in body       # second loop, guide on
    assert "| D | ui | no | 1 | 3 | 3900 | 100 | 3 |" in body
    assert bench.build_table(rows, ["C"]).count("| ? |") >= 1       # more loops than labels


def test_table_median_of_runs(tmp_path):
    rows = [json.loads(line(f"ui-{i}-s0", c, 100 * c, 10)) for i, c in enumerate((1, 3, 5))]
    out = bench.build_table(rows, ["C", "C", "C"])
    assert "| C | ui | no | 3 | 3 | 300 | 10 | 1 |" in out


class FakeHttp:
    """execute forever on /v1/chat; records every request."""

    def __init__(self, script=None):
        self.requests = []
        self.script = script

    def __call__(self, url, body, headers):
        self.requests.append((url, body, headers))
        if self.script:
            return self.script(url, body)
        return {"status": "execute", "tool_name": "add_to_cart", "args": {"product": "blue shirt"}, "plan_id": f"p{len(self.requests)}"}


def test_api_run_respects_call_budget():
    http = FakeHttp()
    summary = bench.api_run("http://x", "tok", "C", runs=10, max_llm_calls=7, http=http, out=lambda s: None)
    assert len(http.requests) == 7
    assert summary["calls"] == 7 and summary["budget_hit"] is True
    assert summary["runs_completed"] == 1  # 5 steps per run cap, then the budget stops the second run


def test_api_run_default_budget_is_20():
    http = FakeHttp()
    summary = bench.api_run("http://x", "tok", "E", runs=100, http=http, out=lambda s: None)
    assert summary["calls"] == 20 and len(http.requests) == 20


def test_api_run_cli_default_budget(monkeypatch):
    seen = {}

    def fake_api_run(*args, **kwargs):
        seen["args"] = args
        return {"runs_completed": 0, "calls": 0, "budget_hit": False}

    monkeypatch.setattr(bench, "api_run", fake_api_run)
    bench.main(["api-run", "--api-base", "http://x", "--token", "t", "--task", "C"])
    assert seen["args"][-1] == 20


def test_api_run_confirms_and_labels_requests():
    def script(url, body):
        if url.endswith("/v1/chat") and not body["tool_results"]:
            return {"status": "needs_confirmation", "plan": {"plan_id": "plan-1", "action_name": "place_order"}}
        if "/v1/confirm/" in url:
            return {"status": "execute", "tool_name": "place_order", "args": {}, "plan_id": "plan-1"}
        return {"status": "done", "answer": "ok"}

    http = FakeHttp(script)
    summary = bench.api_run("http://x/", "tok", "C", runs=1, max_llm_calls=20, http=http, out=lambda s: None)
    urls = [r[0] for r in http.requests]
    assert urls == ["http://x/v1/chat", "http://x/v1/confirm/plan-1", "http://x/v1/chat"]
    assert http.requests[2][1]["tool_results"][0]["tool_name"] == "place_order"
    first = http.requests[0]
    assert first[1]["host_context"]["user_ref"] == "bench" and first[1]["tools"] == bench.TOOLS
    assert first[2]["Authorization"] == "Bearer tok"
    assert bench.CORRELATION_RE.match(first[2]["X-Correlation-ID"])
    assert summary == {"runs_completed": 1, "calls": 3, "budget_hit": False}


def test_table_groups_ext_loops(tmp_path):
    """Extension loops (`ext-<loopId>-s<k>`, incl. bench run ids) group like widget loops."""
    log = tmp_path / "usage.jsonl"
    log.write_text("\n".join([
        line("ext-0f3a9c2e-1b7d-4e8a-9c3f-2d1e5b6a7c8d-s0", 1, 1000, 50, mode="ext"),
        line("ext-0f3a9c2e-1b7d-4e8a-9c3f-2d1e5b6a7c8d-s1", 1, 1100, 40, mode="ext"),
        line("ext-run_C_1-s0", 1, 900, 30, mode="ext"),
        line("ui-aaaa-s0", 1, 800, 20),
    ]) + "\n")
    loops = bench.group_loops(bench.load_usage(str(log)))
    assert [(l["mode"], l["llm_calls"], l["steps"]) for l in loops] == [("ext", 2, 2), ("ext", 1, 1), ("ui", 1, 1)]
