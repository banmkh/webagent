"""Slice B: tool chaining — host-executed tool outputs fed back to the planner.

Contract under test (host_delegated, ADR-0005 Option A):
- /v1/chat accepts `tool_results` (bounded, null-tolerant); absent → prompt and
  behaviour identical to before (no chaining round-trip for single-step requests).
- classify's "more_steps" surfaces as `"chain": true` on the execute descriptor.
- With tool_results present, classify may pick the next action or declare "done".
- "$result:<i>.<field>" arg values are copied VERBATIM from the referenced output and
  still pass the allow-list/IDOR build; refs can never smuggle an id key; unresolvable
  refs → needs_clarification (never a 500, never a silent empty arg).
- tool_results are ephemeral: never logged, never in host_context, only the resolved
  values reach the persisted plan.
"""

import json
import logging
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot import actions, chain
from copilot.app import app

_HOST_CTX = {"session_ref": "sess-chain", "user_ref": "dev-1", "page_url": "", "roles": ["dev"]}

_MANIFEST = {
    "version": 1,
    "actions": [
        {
            "name": "generate_game_content",
            "description": "Write a store-page description from a title and brief.",
            "sensitivity": "L1",
            "method": "POST",
            "path": "/api/copilot/tools/generate_game_content",
            "roles": ["dev"],
            "args": [
                {"name": "title", "required": True},
                {"name": "brief", "required": False},
                {"name": "genre", "required": False},
            ],
        },
        {
            "name": "create_game",
            "description": "Create a new game listing.",
            "sensitivity": "L2",
            "method": "POST",
            "path": "/api/copilot/tools/create_game",
            "roles": ["dev"],
            "args": [
                {"name": "title", "required": True},
                {"name": "description", "required": False},
                {"name": "price", "required": False},
                {"name": "genre", "required": False},
            ],
        },
    ],
}

# Sentinel content: long, multi-line, with characters an LLM would be tempted to "fix".
_INTRO = (
    "You are a child lost in the Dark Forest.\n\nSome creatures — the will-o'-wisps, the "
    "old stag — will guide you; the ghosts & succubi are indifferent; the vampires hunt. "
    "Find the path home, or just get out.  Sentinel: 7f3a-ZULU-9c."
)
_GENERATED = {
    "description": _INTRO,
    "suggestions": [{"original": "astray", "fixed": "lost"}],
    "nested": {"tags": ["horror", "adventure"]},
}
_MSG = "write an intro for darkforest then create the game for $12"


@pytest.fixture(autouse=True)
def chain_env(monkeypatch, tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(_MANIFEST))
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST_PATH", str(path))
    monkeypatch.setenv("COPILOT_EXECUTION_MODE", "host_delegated")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("COPILOT_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("COPILOT_AUTH_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("COPILOT_AUTH_PUBLIC_KEY_PATH", raising=False)
    actions.reset_catalog()
    yield
    actions.reset_catalog()


def _llm(category: str = "action", **fields) -> str:
    return json.dumps({"category": category, "intent": "x", **fields})


def _result(tool_name: str, output, ok: bool = True, args=None) -> dict:
    return {"plan_id": "p-0", "tool_name": tool_name, "args": args or {}, "ok": ok, "output": output}


def _chat(client: TestClient, tool_results=None, message: str = _MSG, **extra):
    body = {"message": message, "host_context": _HOST_CTX, **extra}
    if tool_results is not None:
        body["tool_results"] = tool_results
    return client.post("/v1/chat", json=body)


def _system_texts(mock_llm) -> list[str]:
    messages = mock_llm.await_args.args[0]
    return [m["content"] for m in messages if m["role"] == "system"]


# ── Turn 1: no tool_results → unchanged prompt, chain hint on the descriptor ────────


def test_no_tool_results_keeps_prompt_and_reports_chain_false():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(action_name="generate_game_content",
                                     action_args={"title": "darkforest"}, more_steps=False)
        with TestClient(app) as client:
            body = _chat(client).json()
    assert body["status"] == "execute"
    assert body["tool_name"] == "generate_game_content"
    assert body["chain"] is False
    assert not any("ALREADY EXECUTED" in t for t in _system_texts(mock_llm))


def test_more_steps_sets_chain_true():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(action_name="generate_game_content",
                                     action_args={"title": "darkforest", "brief": "kid, forest"},
                                     more_steps=True)
        with TestClient(app) as client:
            body = _chat(client).json()
    assert body["status"] == "execute"
    assert body["chain"] is True
    assert body["args"] == {"title": "darkforest", "brief": "kid, forest"}
    assert body["plan_id"]


def test_more_steps_must_be_boolean_true():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(action_name="generate_game_content",
                                     action_args={"title": "d"}, more_steps="yes")
        with TestClient(app) as client:
            assert _chat(client).json()["chain"] is False


# ── Turn 2: tool_results → next action with a verbatim $result copy ────────────────


def test_callback_resolves_ref_verbatim_into_confirm_card_and_execution():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(
            action_name="create_game",
            action_args={"title": "darkforest", "description": "$result:0.description", "price": 12},
            more_steps=False,
        )
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED,
                                                        args={"title": "darkforest"})]).json()
            assert body["status"] == "needs_confirmation"
            plan = body["plan"]
            assert plan["action_name"] == "create_game"
            assert plan["action_args"]["description"] == _INTRO  # byte-exact
            assert plan["action_args"]["price"] == 12
            # The ref shorthand never leaks to the card.
            assert "$result" not in json.dumps(plan)

            # The prompt carried the labeled note with the indexed tool and its output.
            note = next(t for t in _system_texts(mock_llm) if "ALREADY EXECUTED" in t)
            assert "[0] generate_game_content(" in note
            assert "7f3a-ZULU-9c" in note
            assert "$result:<i>.<field>" in note

            # Confirm executes the RESOLVED args (they were persisted, not the ref).
            confirmed = client.post(
                f"/v1/confirm/{plan['plan_id']}", json={"host_context": _HOST_CTX}
            ).json()
            assert confirmed["status"] == "execute"
            assert confirmed["args"]["description"] == _INTRO


def test_ref_walks_nested_objects_and_list_indexes():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(
            action_name="create_game",
            action_args={"title": "darkforest", "genre": "$result:0.nested.tags.1"},
        )
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
    assert body["status"] == "needs_confirmation"
    assert body["plan"]["action_args"]["genre"] == "adventure"


def test_verbatim_copy_without_ref_still_works():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(
            action_name="create_game", action_args={"title": "darkforest", "description": _INTRO}
        )
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
    assert body["status"] == "needs_confirmation"
    assert body["plan"]["action_args"]["description"] == _INTRO


# ── Turn N: done ──────────────────────────────────────────────────────────────────


def test_callback_done_returns_narration():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("done", summary="Wrote the intro and created darkforest at $12.")
        with TestClient(app) as client:
            body = _chat(client, tool_results=[
                _result("generate_game_content", _GENERATED),
                _result("create_game", {"id": 42, "title": "darkforest"}),
            ]).json()
    assert body == {"status": "done", "answer": "Wrote the intro and created darkforest at $12."}


def test_done_without_summary_gets_default_text():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("done")
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
    assert body["status"] == "done" and body["answer"]


_LIVE_BROKEN_DONE = (
    '```json\n{\n  "category": "done",\n  "summary": "I have generated a polished store description '
    'for your game "darkforest" and successfully created the game listing with a price of $12.00."\n}\n```'
)


def test_done_with_unescaped_quotes_in_summary_is_recovered():
    # Observed live 2026-08-26: correct verdict, invalid JSON (quotes inside the prose).
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _LIVE_BROKEN_DONE
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
    assert body["status"] == "done"
    assert body["answer"].startswith("I have generated a polished store description for your game \"darkforest\"")
    assert body["answer"].endswith("$12.00.")


def test_broken_done_without_tool_results_still_outlier():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _LIVE_BROKEN_DONE
        with TestClient(app) as client:
            assert _chat(client).json()["status"] == "needs_clarification"


def test_broken_action_json_mid_chain_is_not_recovered_as_done():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = '{"category": "action", "action_name": "create_game", "action_args": {"title": "a "b""}}'
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
    assert body["status"] == "needs_clarification"


def test_retyped_description_with_raw_newlines_parses():
    # Model retyped the multi-line description instead of using a $result ref; the raw
    # newlines inside the JSON string must not sink a correct action verdict.
    raw = ('{"category": "action", "action_name": "create_game", "action_args": {"title": "d", '
           '"description": "Line one.\n\nLine two with a tab\there."}, "more_steps": false}')
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = raw
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
    assert body["status"] == "needs_confirmation"
    assert body["plan"]["action_args"]["description"] == "Line one.\n\nLine two with a tab\there."


def test_lenient_done_unit():
    assert chain.lenient_done("") is None
    assert chain.lenient_done('{"category": "action"}') is None
    assert chain.lenient_done('{"category": "done"}') == ""
    assert chain.lenient_done('{"category":"done","summary":"plain"}') == "plain"
    assert chain.lenient_done(_LIVE_BROKEN_DONE).endswith("$12.00.")


def test_done_without_tool_results_is_treated_as_outlier():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("done", summary="nothing ran")
        with TestClient(app) as client:
            body = _chat(client).json()
    assert body["status"] == "needs_clarification"


# ── Unresolvable / hostile refs ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "ref",
    ["$result:3.description", "$result:0.nope", "$result:0.nested.tags.9", "$result:0.description.x"],
)
def test_unresolvable_ref_asks_for_clarification(ref):
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(action_name="create_game",
                                     action_args={"title": "d", "description": ref})
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
    assert body["status"] == "needs_clarification"
    assert "earlier result" in body["question"]


def test_ref_to_failed_tool_asks_for_clarification():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(action_name="create_game",
                                     action_args={"title": "d", "description": "$result:0.description"})
        with TestClient(app) as client:
            body = _chat(client, tool_results=[
                _result("generate_game_content", {"description": "x"}, ok=False)
            ]).json()
    assert body["status"] == "needs_clarification"


def test_ref_cannot_smuggle_an_id_key():
    # The ref rewrites VALUES only; the key still has to be on the action's allow-list, and
    # *_id keys are IDOR-rejected regardless of where the value came from.
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(
            action_name="create_game",
            action_args={"title": "d", "owner_id": "$result:0.owner_id"},
        )
        with TestClient(app) as client:
            body = _chat(client, tool_results=[
                _result("generate_game_content", {"owner_id": "victim-7", "description": "x"})
            ]).json()
    assert body["status"] == "needs_clarification"
    assert "victim-7" not in json.dumps(body)


# ── Resume after confirm: the confirm card says whether more steps follow ──────────


def test_mid_chain_confirm_card_carries_chain_flag():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(
            action_name="create_game",
            action_args={"title": "darkforest", "description": "$result:0.description"},
            more_steps=True,
        )
        with TestClient(app) as client:
            body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
            assert body["status"] == "needs_confirmation"
            assert body["chain"] is True
            # The confirmed step's descriptor itself carries no chain hint: the HOST owns the
            # resume decision from the context it stashed when it received this card.
            confirmed = client.post(
                f"/v1/confirm/{body['plan']['plan_id']}", json={"host_context": _HOST_CTX}
            ).json()
            assert confirmed["status"] == "execute"
            assert confirmed["chain"] is False


def test_single_step_confirm_card_has_chain_false():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(action_name="create_game", action_args={"title": "solo"})
        with TestClient(app) as client:
            body = _chat(client).json()
    assert body["status"] == "needs_confirmation"
    assert body["chain"] is False


def test_revise_replacement_card_has_chain_false_host_rekeys(monkeypatch):
    # A revised plan is a NEW plan_id; the planner has no chain state, so the replacement
    # card reports chain:false and the host re-keys its stashed context via revised_from.
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(action_name="create_game",
                                     action_args={"title": "darkforest"}, more_steps=True)
        with TestClient(app) as client:
            body = _chat(client).json()
            assert body["chain"] is True
            revised = client.post(
                f"/v1/revise/{body['plan']['plan_id']}",
                json={"args": {"title": "darkforest 2"}, "host_context": _HOST_CTX},
            ).json()
    assert revised["status"] == "needs_confirmation"
    assert revised["plan"]["revised_from"] == body["plan"]["plan_id"]
    assert revised["chain"] is False


# ── Request hygiene ───────────────────────────────────────────────────────────────


def test_tool_results_over_limit_is_422():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock):
        with TestClient(app) as client:
            resp = _chat(client, tool_results=[_result("t", {})] * (chain.MAX_TOOL_RESULTS + 1))
    assert resp.status_code == 422


def test_tool_results_null_and_partial_entries_are_tolerated():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm(action_name="generate_game_content", action_args={"title": "d"})
        with TestClient(app) as client:
            null_body = {"message": _MSG, "host_context": _HOST_CTX, "tool_results": None}
            assert client.post("/v1/chat", json=null_body).status_code == 200
            resp = _chat(client, tool_results=[
                {"tool_name": "generate_game_content", "output": None, "args": None, "ok": None, "plan_id": None}
            ])
    assert resp.status_code == 200


def test_tool_results_never_logged_or_in_host_context(caplog):
    from copilot.result import AgentResult

    captured: dict = {}

    async def _capture(state):
        captured["state"] = state
        return AgentResult(status="done", answer="ok"), state

    with caplog.at_level(logging.DEBUG):
        with patch("copilot.app.run_chat", side_effect=_capture):
            with TestClient(app) as client:
                body = _chat(client, tool_results=[_result("generate_game_content", _GENERATED)]).json()
    assert body["status"] == "done"
    state = captured["state"]
    assert state["tool_results"][0]["output"]["description"] == _INTRO
    assert "tool_results" not in state["host_context"]
    assert "7f3a-ZULU-9c" not in caplog.text


# ── chain.py unit behaviour ───────────────────────────────────────────────────────


def test_sanitize_drops_malformed_and_clamps_count():
    raw = [
        "not a dict",
        {"tool_name": "bad name!", "output": 1},
        {"tool_name": "ok_tool", "output": {"a": 1}, "args": "nope", "plan_id": 12345},
    ] + [{"tool_name": f"t{i}", "output": i} for i in range(10)]
    cleaned = chain.sanitize_tool_results(raw)
    assert len(cleaned) == chain.MAX_TOOL_RESULTS
    assert cleaned[0] == {"plan_id": "12345", "tool_name": "ok_tool", "args": {}, "ok": True, "output": {"a": 1}}


def test_note_truncates_long_outputs_but_refs_see_full_value():
    long_text = "x" * 10_000
    results = chain.sanitize_tool_results([{"tool_name": "gen", "output": {"description": long_text}}])
    note = chain.tool_results_note(results, max_chars=500)
    assert "…[truncated]" in note and len(note) < 1200
    assert chain.resolve_result_refs({"d": "$result:0.description"}, results)["d"] == long_text


def test_resolve_leaves_non_ref_values_and_keys_untouched():
    results = chain.sanitize_tool_results([{"tool_name": "gen", "output": {"n": 3}}])
    args = {"a": "$result:0.n", "b": "plain $result:0.n text", "c": 5, "$result:0.n": "key"}
    out = chain.resolve_result_refs(args, results)
    assert out == {"a": 3, "b": "plain $result:0.n text", "c": 5, "$result:0.n": "key"}
