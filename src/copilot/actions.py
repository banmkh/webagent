"""Action registry: ArgSpec, HTTPCall, ActionBuildCtx, Action, ExecutionAdapter.

The catalog is host-declared: an embedding site provides its own actions via a
JSON manifest (see action_manifest.py + COPILOT_ACTIONS_MANIFEST_PATH). When no
manifest is configured the built-in demo catalog below is used as a fallback.

Five demo actions (paths are illustrative placeholders):
  L1: search_products, get_faq_answer
  L2: update_profile
  L3: checkout, delete_account

Security invariants:
- Identifiers (session_ref, user_ref) come only from ActionBuildCtx, never from LLM args.
- _validate_args rejects any key not in the action's allow-list AND any key that is
  id/org_id/user_id/session_id or ends in _id.
"""

import dataclasses
import os
from typing import Any, Callable, Protocol

import httpx

from copilot.sensitivity import SensitivityLevel

_IDOR_EXACT: frozenset[str] = frozenset({"id", "org_id", "user_id", "session_id"})


def _is_idor_key(key: str) -> bool:
    return key in _IDOR_EXACT or key.endswith("_id")


class ActionError(Exception):
    pass


def editable_arg_specs(action: "Action") -> list[dict[str, Any]]:
    """The action's declared arg allow-list, shaped for the confirm-card edit UI.

    Safe to expose: these are exactly the keys `_validate_args`/the manifest build
    accepts from the LLM — identity keys are never in the spec, and resource ids
    appear only when the host opted them in (`"resource": true`). A user-edited
    value re-enters through the same `action.build()` validation as an LLM value.
    """
    return [
        {"name": a.name, "required": a.required, "description": a.description,
         **({"enum": list(a.enum)} if a.enum else {})}
        for a in action.args
    ]


@dataclasses.dataclass
class ArgSpec:
    name: str
    required: bool
    description: str = ""
    # Closed set of allowed values (host schema `enum` / Literal). Rendered into the
    # classify catalog so the LLM never invents a value, enforced server-side before
    # the host sees it, and offered to the confirm-card edit form.
    enum: tuple[str, ...] | None = None


@dataclasses.dataclass
class HTTPCall:
    method: str
    path: str
    body: Any = None


@dataclasses.dataclass(frozen=True)
class ActionBuildCtx:
    """Identifiers injected server-side from host_context.

    Never sourced from LLM-supplied args.
    """
    session_ref: str = ""
    user_ref: str = ""


@dataclasses.dataclass(frozen=True)
class Action:
    name: str
    description: str
    sensitivity: SensitivityLevel
    args: list[ArgSpec]
    build: Callable[[dict[str, Any], "ActionBuildCtx"], HTTPCall]
    consequences: Callable[[dict[str, Any], "ActionBuildCtx"], list[str]]
    adapter: str = "api"
    # Optional server-side lookup that turns a user-supplied value (e.g. a game
    # title) into a resource id BEFORE build, via a read call on the host API — so
    # the LLM never supplies an id. Declarative dict from the manifest; resolved by
    # action_manifest.resolve_action_args in the execute path. None → no lookup.
    resolve: "dict[str, Any] | None" = None
    # Roles allowed to run this action (from the host manifest). None → no role
    # restriction. Enforced server-side in plan_node / run_confirm against the
    # VERIFIED roles from the signed JWT — the LLM never sets or sees this.
    allowed_roles: "frozenset[str] | None" = None
    # Raw host spec this Action was built from (request-scoped catalogs only) — snapshotted
    # onto the plan row so confirm/revise re-derive from what the user was shown.
    spec: "dict[str, Any] | None" = None


def _validate_args(
    action_name: str,
    args: dict[str, Any],
    allowed: frozenset[str],
) -> None:
    """Raise ActionError if any arg key is unknown or an IDOR / scope-widening key.

    Two-step check (defense in depth):
    1. Key not in allow-list → unknown arg rejection.
    2. Key is an identifier (exact match or _id suffix) → scope-widening rejection.
    """
    for key in args:
        if key not in allowed:
            raise ActionError(f"{action_name}: unexpected argument key: {key!r}")
        if _is_idor_key(key):
            raise ActionError(f"{action_name}: IDOR-rejected key: {key!r}")


# ── search_products (L1) ──────────────────────────────────────────────────────

_SEARCH_PRODUCTS_ALLOWED = frozenset({"query"})


def _search_products_build(args: dict[str, Any], ctx: ActionBuildCtx) -> HTTPCall:
    _validate_args("search_products", args, _SEARCH_PRODUCTS_ALLOWED)
    query = args.get("query")
    if not query or not isinstance(query, str):
        raise ActionError("search_products: query is required")
    from urllib.parse import quote
    return HTTPCall(method="GET", path=f"/products?q={quote(query.strip(), safe='')}")


def _search_products_consequences(args: dict[str, Any], ctx: ActionBuildCtx) -> list[str]:
    return []


# ── get_faq_answer (L1) ───────────────────────────────────────────────────────

_GET_FAQ_ALLOWED = frozenset({"query"})


def _get_faq_build(args: dict[str, Any], ctx: ActionBuildCtx) -> HTTPCall:
    _validate_args("get_faq_answer", args, _GET_FAQ_ALLOWED)
    query = args.get("query")
    if not query or not isinstance(query, str):
        raise ActionError("get_faq_answer: query is required")
    from urllib.parse import quote
    return HTTPCall(method="GET", path=f"/faq?q={quote(query.strip(), safe='')}")


def _get_faq_consequences(args: dict[str, Any], ctx: ActionBuildCtx) -> list[str]:
    return []


# ── update_profile (L2) ───────────────────────────────────────────────────────

_UPDATE_PROFILE_ALLOWED = frozenset({"display_name", "email"})


def _update_profile_build(args: dict[str, Any], ctx: ActionBuildCtx) -> HTTPCall:
    _validate_args("update_profile", args, _UPDATE_PROFILE_ALLOWED)
    body: dict[str, Any] = {}
    if "display_name" in args:
        val = args["display_name"]
        if not isinstance(val, str):
            raise ActionError("update_profile: display_name must be a string")
        body["display_name"] = val.strip()
    if "email" in args:
        val = args["email"]
        if not isinstance(val, str):
            raise ActionError("update_profile: email must be a string")
        body["email"] = val.strip()
    if not body:
        raise ActionError("update_profile: at least one field (display_name or email) is required")
    return HTTPCall(method="PATCH", path="/profile", body=body)


def _update_profile_consequences(args: dict[str, Any], ctx: ActionBuildCtx) -> list[str]:
    return ["Update your profile information"]


# ── checkout (L3) ────────────────────────────────────────────────────────────

_CHECKOUT_ALLOWED = frozenset({"quantity"})


def _checkout_build(args: dict[str, Any], ctx: ActionBuildCtx) -> HTTPCall:
    _validate_args("checkout", args, _CHECKOUT_ALLOWED)
    quantity = args.get("quantity")
    if quantity is None:
        raise ActionError("checkout: quantity is required")
    body: dict[str, Any] = {
        "user_ref": ctx.user_ref,
        "quantity": quantity,
    }
    return HTTPCall(method="POST", path="/orders", body=body)


def _checkout_consequences(args: dict[str, Any], ctx: ActionBuildCtx) -> list[str]:
    qty = args.get("quantity", "some")
    return [
        f"Place an order for {qty} item(s)",
        "Charge your saved payment method",
    ]


# ── delete_account (L3) ──────────────────────────────────────────────────────

_DELETE_ACCOUNT_ALLOWED = frozenset({"reason"})


def _delete_account_build(args: dict[str, Any], ctx: ActionBuildCtx) -> HTTPCall:
    _validate_args("delete_account", args, _DELETE_ACCOUNT_ALLOWED)
    body: dict[str, Any] = {"user_ref": ctx.user_ref}
    if "reason" in args:
        body["reason"] = str(args["reason"])
    return HTTPCall(method="DELETE", path="/account", body=body)


def _delete_account_consequences(args: dict[str, Any], ctx: ActionBuildCtx) -> list[str]:
    return [
        "Permanently delete your account",
        "Remove all your data and preferences",
    ]


# ── Action catalog ────────────────────────────────────────────────────────────

_SEARCH_PRODUCTS = Action(
    name="search_products",
    description="Search the product catalogue. Required: query.",
    sensitivity=SensitivityLevel.L1_AUTONOMOUS,
    args=[ArgSpec(name="query", required=True, description="Search query string")],
    build=_search_products_build,
    consequences=_search_products_consequences,
)

_GET_FAQ_ANSWER = Action(
    name="get_faq_answer",
    description="Look up an FAQ entry. Required: query.",
    sensitivity=SensitivityLevel.L1_AUTONOMOUS,
    args=[ArgSpec(name="query", required=True, description="Question or topic to look up")],
    build=_get_faq_build,
    consequences=_get_faq_consequences,
)

_UPDATE_PROFILE = Action(
    name="update_profile",
    description="Update the user's profile. Optional: display_name, email.",
    sensitivity=SensitivityLevel.L2_CONFIRM,
    args=[
        ArgSpec(name="display_name", required=False, description="New display name"),
        ArgSpec(name="email", required=False, description="New email address"),
    ],
    build=_update_profile_build,
    consequences=_update_profile_consequences,
)

_CHECKOUT = Action(
    name="checkout",
    description="Place an order for items in the cart. Required: quantity.",
    sensitivity=SensitivityLevel.L3_CRITICAL,
    args=[ArgSpec(name="quantity", required=True, description="Number of items to order")],
    build=_checkout_build,
    consequences=_checkout_consequences,
)

_DELETE_ACCOUNT = Action(
    name="delete_account",
    description="Permanently delete the user account. Optional: reason.",
    sensitivity=SensitivityLevel.L3_CRITICAL,
    args=[ArgSpec(name="reason", required=False, description="Reason for deletion")],
    build=_delete_account_build,
    consequences=_delete_account_consequences,
)

# Built-in demo actions — the fallback catalog when no host manifest is
# configured. A host that embeds the co-pilot normally declares its OWN actions
# via a manifest (see action_manifest.py + COPILOT_ACTIONS_MANIFEST_PATH); these
# illustrative actions keep the pipeline exercisable with no manifest present.
_DEMO_CATALOG: dict[str, Action] = {
    _SEARCH_PRODUCTS.name: _SEARCH_PRODUCTS,
    _GET_FAQ_ANSWER.name: _GET_FAQ_ANSWER,
    _UPDATE_PROFILE.name: _UPDATE_PROFILE,
    _CHECKOUT.name: _CHECKOUT,
    _DELETE_ACCOUNT.name: _DELETE_ACCOUNT,
}

_CATALOG_CACHE: dict[str, Action] | None = None


def _build_catalog() -> dict[str, Action]:
    """Host manifest if configured, else the built-in demo catalog."""
    # Deferred import: action_manifest imports from this module (avoid a cycle).
    from copilot.action_manifest import load_manifest_actions

    manifest_actions = load_manifest_actions()
    if manifest_actions is not None:
        return {a.name: a for a in manifest_actions}
    return dict(_DEMO_CATALOG)


def _get_catalog() -> dict[str, Action]:
    global _CATALOG_CACHE
    if _CATALOG_CACHE is None:
        _CATALOG_CACHE = _build_catalog()
    return _CATALOG_CACHE


def reset_catalog() -> None:
    """Drop the cached catalog so the next access reloads (manifest reload / tests)."""
    global _CATALOG_CACHE
    _CATALOG_CACHE = None


def catalog() -> list[Action]:
    """Return all registered actions (host manifest or built-in demo fallback)."""
    return list(_get_catalog().values())


def get_action(name: str) -> Action | None:
    """Look up an action by name. Returns None if not found."""
    return _get_catalog().get(name)


def lookup_action(name: str, tools: "dict[str, Action] | None") -> Action | None:
    """Resolve an action against the request-scoped catalog when the host sent one
    (`tools` is a dict, possibly empty → nothing outside it exists), else the static
    registry. Nodes must use this instead of get_action() so a host-scoped request can
    never reach a tool the host did not offer."""
    if tools is not None:
        return tools.get(name)
    return get_action(name)


# ── Execution adapters ────────────────────────────────────────────────────────


class ExecutionAdapter(Protocol):
    async def execute(self, call: HTTPCall, bearer: str | None = None) -> dict[str, Any]:
        """Execute the HTTP call and return {status_code, ok, body}.

        `bearer` is the caller's VERIFIED host-signed user JWT, forwarded so the
        host API sees the real user and applies its own authorization. None → the
        call is made anonymously (dev-open mode / read paths with no auth key).
        """
        ...


class ApiExecutionAdapter:
    """Forwards the HTTPCall to the host application API via httpx.

    The httpx.AsyncClient is lazily created on the first execute() call and
    reused for subsequent calls. Call aclose() in the app lifespan shutdown to
    release the connection pool.

    When a `bearer` token is supplied it is forwarded verbatim as the
    `Authorization` header so the host API authenticates the call AS THE USER
    (the copilot introduces no trust anchor of its own — it can only do what the
    user's own token permits). The token is never persisted or logged here.
    """

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient()
        return self._client

    async def execute(self, call: HTTPCall, bearer: str | None = None) -> dict[str, Any]:
        client = self._get_client()
        headers = {"Authorization": f"Bearer {bearer}"} if bearer else None
        resp = await client.request(
            method=call.method,
            url=self._base_url + call.path,
            json=call.body,
            headers=headers,
        )
        body = None
        if resp.content:
            try:
                body = resp.json()
            except Exception:
                body = resp.text
        return {
            "status_code": resp.status_code,
            "ok": resp.is_success,
            "body": body,
        }

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


class _UiAutomationStub:
    """Deferred UI-automation adapter — not yet implemented."""

    async def execute(self, call: HTTPCall, bearer: str | None = None) -> dict[str, Any]:
        raise NotImplementedError("ui_automation adapter is not yet implemented")


# ── Shared adapter singleton ──────────────────────────────────────────────────
# The app lifespan calls init_shared_adapter() on startup and close_shared_adapter()
# on shutdown. get_adapter("api") returns this singleton for connection reuse.
# Tests that bypass the lifespan get a lazily-created fallback whose httpx client
# is never created (because execute() is patched at class level).

_SHARED_ADAPTER: "ApiExecutionAdapter | None" = None


def init_shared_adapter(base_url: str) -> None:
    """Initialize the shared API adapter. Called by app lifespan on startup."""
    global _SHARED_ADAPTER
    _SHARED_ADAPTER = ApiExecutionAdapter(base_url)


async def close_shared_adapter() -> None:
    """Close the shared API adapter. Called by app lifespan on shutdown."""
    global _SHARED_ADAPTER
    if _SHARED_ADAPTER is not None:
        await _SHARED_ADAPTER.aclose()
        _SHARED_ADAPTER = None


def get_shared_adapter(base_url: str = "") -> "ApiExecutionAdapter":
    """Return the shared API adapter, creating a fallback for tests/dev if needed."""
    global _SHARED_ADAPTER
    if _SHARED_ADAPTER is None:
        url = base_url or os.environ.get("HOST_API_BASE_URL", "http://localhost:8000")
        _SHARED_ADAPTER = ApiExecutionAdapter(url)
    return _SHARED_ADAPTER


def get_adapter(name: str, base_url: str = "") -> "ExecutionAdapter":
    """Public factory for ExecutionAdapters.

    Hides each adapter's constructor signature. The 'api' adapter returns the
    process-wide shared singleton (for connection reuse). Other adapters create
    new instances per call.

    Raises ValueError for unknown adapter names.
    """
    if name == "api":
        return get_shared_adapter(base_url)
    if name == "ui_automation":
        return _UiAutomationStub()
    raise ValueError(f"Unknown adapter: {name!r}")
