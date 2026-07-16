"""Tests for copilot.actions."""

import pytest

from copilot.actions import (
    ActionBuildCtx,
    ActionError,
    HTTPCall,
    _validate_args,
    catalog,
    get_action,
)
from copilot.sensitivity import SensitivityLevel


# ── catalog / get_action ─────────────────────────────────────────────────────

def test_catalog_contains_all_five_actions():
    names = {a.name for a in catalog()}
    assert names == {"search_products", "get_faq_answer", "update_profile", "checkout", "delete_account"}


def test_get_action_returns_action():
    assert get_action("search_products") is not None
    assert get_action("checkout") is not None


def test_get_action_unknown_returns_none():
    assert get_action("nonexistent_action") is None


# ── _validate_args ────────────────────────────────────────────────────────────

def test_validate_args_accepts_known_key():
    _validate_args("search_products", {"query": "shoes"}, frozenset({"query"}))


def test_validate_args_rejects_unknown_key():
    with pytest.raises(ActionError, match="unexpected argument key"):
        _validate_args("search_products", {"query": "shoes", "extra": "x"}, frozenset({"query"}))


def test_validate_args_rejects_id_key():
    with pytest.raises(ActionError, match="IDOR-rejected"):
        _validate_args("action", {"id": "123"}, frozenset({"id"}))


def test_validate_args_rejects_org_id_key():
    with pytest.raises(ActionError, match="IDOR-rejected"):
        _validate_args("action", {"org_id": "org1"}, frozenset({"org_id"}))


def test_validate_args_rejects_user_id_key():
    with pytest.raises(ActionError, match="IDOR-rejected"):
        _validate_args("action", {"user_id": "u1"}, frozenset({"user_id"}))


def test_validate_args_rejects_session_id_key():
    with pytest.raises(ActionError, match="IDOR-rejected"):
        _validate_args("action", {"session_id": "s1"}, frozenset({"session_id"}))


def test_validate_args_rejects_any_id_suffix():
    with pytest.raises(ActionError, match="IDOR-rejected"):
        _validate_args("action", {"product_id": "p1"}, frozenset({"product_id"}))


def test_validate_args_empty_args_ok():
    _validate_args("action", {}, frozenset({"query"}))


# ── search_products (L1) ──────────────────────────────────────────────────────

def test_search_products_builds_get():
    action = get_action("search_products")
    ctx = ActionBuildCtx(session_ref="s1", user_ref="u1")
    call = action.build({"query": "shoes"}, ctx)
    assert call.method == "GET"
    assert "products" in call.path
    assert "shoes" in call.path


def test_search_products_missing_query_raises():
    action = get_action("search_products")
    ctx = ActionBuildCtx()
    with pytest.raises(ActionError):
        action.build({}, ctx)


def test_search_products_unknown_arg_raises():
    action = get_action("search_products")
    ctx = ActionBuildCtx()
    with pytest.raises(ActionError, match="unexpected argument key"):
        action.build({"query": "shoes", "user_id": "x"}, ctx)


def test_search_products_sensitivity_l1():
    assert get_action("search_products").sensitivity == SensitivityLevel.L1_AUTONOMOUS


# ── get_faq_answer (L1) ───────────────────────────────────────────────────────

def test_get_faq_builds_get():
    action = get_action("get_faq_answer")
    ctx = ActionBuildCtx()
    call = action.build({"query": "return policy"}, ctx)
    assert call.method == "GET"
    assert "faq" in call.path


def test_get_faq_missing_query_raises():
    action = get_action("get_faq_answer")
    with pytest.raises(ActionError):
        action.build({}, ActionBuildCtx())


# ── update_profile (L2) ───────────────────────────────────────────────────────

def test_update_profile_builds_patch():
    action = get_action("update_profile")
    ctx = ActionBuildCtx(session_ref="s1", user_ref="u1")
    call = action.build({"display_name": "Alice"}, ctx)
    assert call.method == "PATCH"
    assert call.body["display_name"] == "Alice"


def test_update_profile_no_id_in_args():
    action = get_action("update_profile")
    ctx = ActionBuildCtx(user_ref="u1")
    # user_id is not an allowed arg → rejected
    with pytest.raises(ActionError):
        action.build({"display_name": "Alice", "user_id": "u1"}, ctx)


def test_update_profile_empty_raises():
    action = get_action("update_profile")
    ctx = ActionBuildCtx()
    with pytest.raises(ActionError, match="at least one field"):
        action.build({}, ctx)


def test_update_profile_sensitivity_l2():
    assert get_action("update_profile").sensitivity == SensitivityLevel.L2_CONFIRM


# ── checkout (L3) ────────────────────────────────────────────────────────────

def test_checkout_builds_post():
    action = get_action("checkout")
    ctx = ActionBuildCtx(session_ref="s1", user_ref="u1")
    call = action.build({"quantity": 2}, ctx)
    assert call.method == "POST"
    assert "orders" in call.path
    assert call.body["quantity"] == 2


def test_checkout_identifier_from_ctx_not_args():
    action = get_action("checkout")
    ctx = ActionBuildCtx(session_ref="s1", user_ref="real-user")
    call = action.build({"quantity": 1}, ctx)
    # user_ref in body comes from ctx, not from args
    assert call.body["user_ref"] == "real-user"


def test_checkout_missing_quantity_raises():
    action = get_action("checkout")
    with pytest.raises(ActionError):
        action.build({}, ActionBuildCtx())


def test_checkout_unknown_arg_raises():
    action = get_action("checkout")
    with pytest.raises(ActionError, match="unexpected argument key"):
        action.build({"quantity": 1, "discount_code": "SAVE10"}, ActionBuildCtx())


def test_checkout_sensitivity_l3():
    assert get_action("checkout").sensitivity == SensitivityLevel.L3_CRITICAL


def test_checkout_consequences_list():
    action = get_action("checkout")
    ctx = ActionBuildCtx()
    consequences = action.consequences({"quantity": 3}, ctx)
    assert isinstance(consequences, list)
    assert len(consequences) > 0


# ── delete_account (L3) ──────────────────────────────────────────────────────

def test_delete_account_builds_delete():
    action = get_action("delete_account")
    ctx = ActionBuildCtx(user_ref="u1")
    call = action.build({}, ctx)
    assert call.method == "DELETE"


def test_delete_account_identifier_from_ctx():
    action = get_action("delete_account")
    ctx = ActionBuildCtx(user_ref="u42")
    call = action.build({}, ctx)
    assert call.body["user_ref"] == "u42"


def test_delete_account_sensitivity_l3():
    assert get_action("delete_account").sensitivity == SensitivityLevel.L3_CRITICAL


def test_delete_account_consequences():
    action = get_action("delete_account")
    consequences = action.consequences({}, ActionBuildCtx())
    assert len(consequences) >= 2


def test_scope_widening_rejected_even_if_in_allowed():
    """_validate_args rejects *_id keys regardless of whether they appear in allowed."""
    with pytest.raises(ActionError, match="IDOR-rejected"):
        _validate_args("test", {"product_id": "p1"}, frozenset({"product_id"}))


# ── ApiExecutionAdapter: user-JWT forwarding ─────────────────────────────────


@pytest.mark.asyncio
async def test_adapter_forwards_bearer_as_authorization_header():
    """A supplied bearer is forwarded verbatim so the host API sees the user."""
    import httpx

    from copilot.actions import ApiExecutionAdapter

    captured: dict[str, str | None] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json={"ok": True})

    adapter = ApiExecutionAdapter("http://host.test")
    adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        out = await adapter.execute(HTTPCall("PATCH", "/profile", {"x": 1}), bearer="tok-123")
    finally:
        await adapter.aclose()

    assert captured["auth"] == "Bearer tok-123"
    assert out["status_code"] == 200
    assert out["ok"] is True


@pytest.mark.asyncio
async def test_adapter_omits_authorization_when_no_bearer():
    """No bearer → no Authorization header (anonymous host call, dev-open mode)."""
    import httpx

    from copilot.actions import ApiExecutionAdapter

    captured: dict[str, str | None] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json={})

    adapter = ApiExecutionAdapter("http://host.test")
    adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        await adapter.execute(HTTPCall("GET", "/products?q=x"))
    finally:
        await adapter.aclose()

    assert captured["auth"] is None
