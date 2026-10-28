"""Host-declared action manifest → dynamic Action registry.

The co-pilot is host-agnostic: any website that embeds it declares its OWN
actions in a JSON manifest (endpoint, args, sensitivity, consequences) instead
of the co-pilot hard-coding them. This module parses such a manifest into the
same `Action` objects the built-in demo catalog uses, so the classifier prompt,
plan/guard/execute pipeline, and confirm flow all work unchanged.

Manifest shape (version 1):

    {
      "version": 1,
      "actions": [
        {
          "name": "topup_wallet",
          "description": "Add funds to the user's wallet. Required: amount.",
          "sensitivity": "L2",              # L1 | L2 | L3 (or full enum names)
          "method": "POST",
          "path": "/api/wallet/topup",       # may contain {arg} placeholders
          "args": [
            {"name": "amount", "required": true,
             "description": "Amount to add (positive number)"}
          ],
          "body": {"amount": "{amount}"},    # template; {arg} and {ctx.user_ref}
          "consequences": ["Add {amount} to your wallet balance"]
        }
      ]
    }

Security model (generic, host-independent) — the same invariants the built-in
catalog enforces, applied to declared actions:

- Identity/scope identifiers (`id`, `user_id`, `org_id`, `session_id`,
  `account_id`, `tenant_id`) can NEVER be supplied by the LLM. They are hard-
  rejected as arguments regardless of the manifest, and are only ever injected
  server-side from ActionBuildCtx via `{ctx.user_ref}` / `{ctx.session_ref}`.
- Any other `*_id` argument is rejected UNLESS the arg is explicitly declared
  `"resource": true` in the manifest — this is the opt-in for user-selectable
  resource ids (e.g. `game_id` for "buy this game"). The host takes
  responsibility for resource ids it marks selectable.
- Unknown argument keys (not in the action's declared arg list) are rejected.
- `{ctx.*}` placeholders resolve ONLY to ActionBuildCtx fields, never to args,
  so a template can inject the authenticated user_ref but an arg named
  "user_ref" can never override it.
"""

from __future__ import annotations

import dataclasses

import json
import os
import re
from typing import Any
from urllib.parse import quote

from copilot.actions import Action, ActionBuildCtx, ActionError, ArgSpec, HTTPCall, _is_idor_key
from copilot.sensitivity import SensitivityLevel, parse_level

# Identity/scope ids that must NEVER be LLM-supplied, even if a manifest tries to
# declare them as resource args. Injected server-side from ActionBuildCtx only.
_IDENTITY_DENYLIST: frozenset[str] = frozenset(
    {"id", "user_id", "org_id", "session_id", "account_id", "tenant_id"}
)

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_.]+)\}")


class ManifestError(Exception):
    """A host action manifest is malformed or violates a security invariant."""


def _resolve_ctx(name: str, ctx: ActionBuildCtx) -> str:
    """Resolve a {ctx.<field>} placeholder to a server-authoritative identifier."""
    field = name[len("ctx."):]
    if field == "user_ref":
        return ctx.user_ref
    if field == "session_ref":
        return ctx.session_ref
    raise ActionError(f"unknown context field in template: {name!r}")


def _substitute_str(template: str, args: dict[str, Any], ctx: ActionBuildCtx, *, url: bool) -> str:
    """Substitute {arg} / {ctx.field} placeholders in a string template.

    `url=True` percent-encodes each substituted value (for path segments/queries).
    A placeholder whose arg is absent resolves to an empty string.
    """
    def repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if key.startswith("ctx."):
            val = _resolve_ctx(key, ctx)
        else:
            val = args.get(key, "")
        val = "" if val is None else str(val)
        return quote(val, safe="") if url else val

    return _PLACEHOLDER_RE.sub(repl, template)


def _substitute_body(
    template: Any, args: dict[str, Any], ctx: ActionBuildCtx
) -> Any:
    """Build a request body from a template.

    - dict: each value is templated; a key whose SOLE placeholder references an
      absent optional arg is DROPPED (so optional fields don't send empty values).
    - str "{arg}"/"{ctx.field}": resolved to the raw value (preserving arg type
      when the whole string is a single placeholder — e.g. a number stays a number).
    - other JSON scalars/lists: passed through / recursed.
    """
    if isinstance(template, dict):
        out: dict[str, Any] = {}
        for key, val in template.items():
            resolved, present = _substitute_value(val, args, ctx)
            if present:
                out[key] = resolved
        return out
    if isinstance(template, list):
        return [_substitute_value(v, args, ctx)[0] for v in template]
    resolved, _ = _substitute_value(template, args, ctx)
    return resolved


def _substitute_value(template: Any, args: dict[str, Any], ctx: ActionBuildCtx) -> tuple[Any, bool]:
    """Resolve one body value. Returns (value, present).

    `present` is False only when the value is exactly a single `{arg}` placeholder
    and that arg was not supplied — signalling the caller to drop the key.
    """
    if not isinstance(template, str):
        return template, True
    whole = _PLACEHOLDER_RE.fullmatch(template)
    if whole:
        key = whole.group(1)
        if key.startswith("ctx."):
            return _resolve_ctx(key, ctx), True
        if key not in args:
            return None, False
        return args[key], True
    # Mixed string with embedded placeholders → always a string.
    return _substitute_str(template, args, ctx, url=False), True


def _validate_manifest_args(
    action_name: str,
    args: dict[str, Any],
    specs: list[ArgSpec],
    resource_args: frozenset[str],
    resolved_keys: frozenset[str] = frozenset(),
) -> None:
    """Reject unknown keys, identity ids, and undeclared *_id keys; enforce required.

    `resolved_keys` are server-produced ids injected by resolve_action_args (never
    LLM-supplied, and overwritten from a trusted lookup each call) — allowed as
    known keys and permitted as *_id, but never advertised in the action's args.
    """
    allowed = {s.name for s in specs} | resolved_keys
    for key in args:
        if key not in allowed:
            raise ActionError(f"{action_name}: unexpected argument key: {key!r}")
        if key in _IDENTITY_DENYLIST:
            raise ActionError(f"{action_name}: IDOR-rejected identity key: {key!r}")
        if _is_idor_key(key) and key not in resource_args and key not in resolved_keys:
            raise ActionError(f"{action_name}: IDOR-rejected id key (not declared resource): {key!r}")
    for spec in specs:
        if spec.required and (spec.name not in args or args[spec.name] in (None, "")):
            raise ActionError(f"{action_name}: {spec.name} is required")
        # Closed-set args: refuse an invented value here (→ needs_clarification naming the
        # allowed values) instead of letting the host 422 it after a full round-trip.
        if spec.enum and spec.name in args and args[spec.name] not in (None, ""):
            if str(args[spec.name]) not in spec.enum:
                raise ActionError(
                    f"{action_name}: {spec.name} must be one of {'|'.join(spec.enum)}"
                )


def _make_build(
    spec: dict[str, Any],
    specs: list[ArgSpec],
    resource_args: frozenset[str],
    resolved_keys: frozenset[str] = frozenset(),
):
    name = spec["name"]
    method = spec["method"].upper()
    path_tmpl = spec["path"]
    body_tmpl = spec.get("body")

    def build(args: dict[str, Any], ctx: ActionBuildCtx) -> HTTPCall:
        _validate_manifest_args(name, args, specs, resource_args, resolved_keys)
        path = _substitute_str(path_tmpl, args, ctx, url=True)
        body = _substitute_body(body_tmpl, args, ctx) if body_tmpl is not None else None
        if isinstance(body, dict) and not body:
            body = None
        return HTTPCall(method=method, path=path, body=body)

    return build


def _make_consequences(spec: dict[str, Any]):
    templates = spec.get("consequences", []) or []

    def consequences(args: dict[str, Any], ctx: ActionBuildCtx) -> list[str]:
        return [_substitute_str(t, args, ctx, url=False) for t in templates]

    return consequences


def _build_action(spec: dict[str, Any]) -> Action:
    if not isinstance(spec, dict):
        raise ManifestError(f"action entry must be an object, got {type(spec).__name__}")
    for required in ("name", "description", "sensitivity", "method", "path"):
        if required not in spec:
            raise ManifestError(f"action missing required field {required!r}: {spec!r}")

    try:
        level: SensitivityLevel = parse_level(str(spec["sensitivity"]))
    except ValueError as exc:
        raise ManifestError(f"action {spec['name']!r}: {exc}") from exc

    raw_args = spec.get("args", []) or []
    specs: list[ArgSpec] = []
    resource_args: set[str] = set()
    for a in raw_args:
        if "name" not in a:
            raise ManifestError(f"action {spec['name']!r}: arg missing 'name'")
        aname = a["name"]
        if aname in _IDENTITY_DENYLIST:
            raise ManifestError(
                f"action {spec['name']!r}: arg {aname!r} is an identity id and cannot be an argument"
            )
        if a.get("resource"):
            resource_args.add(aname)
        enum = a.get("enum")
        if enum is not None and (not isinstance(enum, list) or not enum
                                 or not all(isinstance(v, str) for v in enum)):
            raise ManifestError(f"action {spec['name']!r}: arg {aname!r} enum must be a non-empty list of strings")
        specs.append(
            ArgSpec(
                name=aname,
                required=bool(a.get("required", False)),
                description=a.get("description", ""),
                enum=tuple(enum) if enum else None,
            )
        )

    resolve = _validate_resolve(spec)
    resolved_keys = frozenset({resolve["into"]}) if resolve else frozenset()

    raw_roles = spec.get("roles")
    allowed_roles = frozenset(str(r) for r in raw_roles) if raw_roles else None

    return Action(
        name=spec["name"],
        description=spec["description"],
        sensitivity=level,
        args=specs,
        build=_make_build(spec, specs, frozenset(resource_args), resolved_keys),
        consequences=_make_consequences(spec),
        adapter=spec.get("adapter", "api"),
        resolve=resolve,
        allowed_roles=allowed_roles,
    )


def _validate_resolve(spec: dict[str, Any]) -> dict[str, Any] | None:
    """Validate an optional `resolve` block (title → id server-side lookup)."""
    resolve = spec.get("resolve")
    if resolve is None:
        return None
    name = spec["name"]
    if not isinstance(resolve, dict):
        raise ManifestError(f"action {name!r}: resolve must be an object")
    for key in ("from", "into", "path"):
        if key not in resolve:
            raise ManifestError(f"action {name!r}: resolve missing {key!r}")
    into = resolve["into"]
    if into in _IDENTITY_DENYLIST:
        raise ManifestError(f"action {name!r}: resolve 'into' cannot be an identity id ({into!r})")
    # `into` is server-produced, so it may be a *_id (that is the whole point).
    return resolve


MAX_REQUEST_TOOLS = 64


def build_request_tools(specs: list[dict[str, Any]]) -> dict[str, Action]:
    """Per-request tool catalog (host_delegated): the HOST sends exactly the tools this
    user may use right now, and the planner plans against those instead of the static
    manifest. Same entry shape as a manifest action minus method/path (inert under
    host_delegated — defaulted to the gateway convention). Raises ManifestError on a
    malformed spec, a duplicate name, or too many tools.
    """
    if len(specs) > MAX_REQUEST_TOOLS:
        raise ManifestError(f"too many tools: {len(specs)} > {MAX_REQUEST_TOOLS}")
    tools: dict[str, Action] = {}
    for spec in specs:
        if not isinstance(spec, dict):
            raise ManifestError("tool entry must be an object")
        spec = dict(spec)
        spec.setdefault("method", "POST")
        spec.setdefault("path", f"/api/copilot/tools/{spec.get('name', '')}")
        action = _build_action(spec)
        if action.name in tools:
            raise ManifestError(f"duplicate tool name: {action.name!r}")
        tools[action.name] = dataclasses.replace(action, spec=spec)
    return tools


def action_from_snapshot(spec: dict[str, Any]) -> Action:
    """Rebuild the Action a stored plan was made with, from the host spec snapshot on the
    plan row — so /confirm and /revise re-derive sensitivity/args from what the user was
    shown, without the host resending its catalog."""
    if spec.get("kind") == "ui":
        from copilot.site_profile import site_profile
        from copilot.ui_agent import UiRefusal, action_from_ui_snapshot

        try:
            return action_from_ui_snapshot(spec, site_profile().ui_guide)
        except UiRefusal as exc:
            raise ManifestError(f"ui step refused: {exc.code}") from exc
    return build_request_tools([spec])[spec["name"]]


def parse_manifest(data: dict[str, Any]) -> list[Action]:
    """Parse a manifest dict into a list of Action objects. Raises ManifestError."""
    if not isinstance(data, dict):
        raise ManifestError("manifest must be a JSON object")
    version = data.get("version", 1)
    if version != 1:
        raise ManifestError(f"unsupported manifest version: {version!r}")
    actions_raw = data.get("actions")
    if not isinstance(actions_raw, list):
        raise ManifestError("manifest 'actions' must be a list")
    actions = [_build_action(a) for a in actions_raw]
    names = [a.name for a in actions]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise ManifestError(f"duplicate action names in manifest: {sorted(dupes)}")
    return actions


def load_manifest_actions() -> list[Action] | None:
    """Load actions from the env-configured manifest, or None if unconfigured.

    `COPILOT_ACTIONS_MANIFEST_PATH` wins (a file path); else
    `COPILOT_ACTIONS_MANIFEST` is parsed as inline JSON. A configured-but-broken
    manifest raises ManifestError (fail fast) rather than silently falling back.
    """
    path = os.environ.get("COPILOT_ACTIONS_MANIFEST_PATH", "").strip()
    inline = os.environ.get("COPILOT_ACTIONS_MANIFEST", "").strip()
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            raise ManifestError(f"could not load manifest at {path!r}: {exc}") from exc
        return parse_manifest(data)
    if inline:
        try:
            data = json.loads(inline)
        except json.JSONDecodeError as exc:
            raise ManifestError(f"COPILOT_ACTIONS_MANIFEST is not valid JSON: {exc}") from exc
        return parse_manifest(data)
    return None


async def resolve_action_args(
    action: Action,
    args: dict[str, Any],
    ctx: ActionBuildCtx,
    adapter: Any,
    bearer: str | None = None,
) -> dict[str, Any]:
    """Run an action's `resolve` lookup (if any) and return args with the id injected.

    A `resolve` block turns a user-supplied value (e.g. a game title) into a
    resource id via a READ call on the host API, so the LLM never has to supply
    the id. The lookup is done with the SAME forwarded user token, so it only sees
    what the user may see. Returns args unchanged when the action has no resolve
    block. Raises ActionError on a missing/failed lookup or an ambiguous match —
    the caller maps that to a refusal so nothing is executed against a wrong id.
    """
    spec = action.resolve
    if not spec:
        return args

    from_arg = spec["from"]
    into = spec["into"]
    query = args.get(from_arg)
    if query in (None, ""):
        raise ActionError(f"{action.name}: {from_arg!r} is required to resolve {into!r}")

    path = _substitute_str(spec["path"], args, ctx, url=True)
    call = HTTPCall(method=str(spec.get("method", "GET")).upper(), path=path)
    result = await adapter.execute(call, bearer=bearer)
    if not result.get("ok"):
        raise ActionError(
            f"{action.name}: lookup for {from_arg}={query!r} failed "
            f"(status {result.get('status_code')})"
        )

    body = result.get("body")
    items = body.get(spec["list_key"]) if spec.get("list_key") else body
    if not isinstance(items, list) or not items:
        raise ActionError(f"{action.name}: no match found for {from_arg}={query!r}")

    id_field = spec.get("id_field", "id")
    match_field = spec.get("match_field")
    chosen: dict[str, Any] | None = None
    if match_field:
        q = str(query).strip().lower()
        exact = [it for it in items if isinstance(it, dict) and str(it.get(match_field, "")).strip().lower() == q]
        if len(exact) == 1:
            chosen = exact[0]
        elif len(exact) > 1:
            raise ActionError(f"{action.name}: {query!r} matches more than one item — please be more specific")
    if chosen is None:
        if len(items) == 1 and isinstance(items[0], dict):
            chosen = items[0]
        else:
            names = ", ".join(
                str(it.get(match_field or id_field)) for it in items[:5] if isinstance(it, dict)
            )
            raise ActionError(f"{action.name}: {query!r} is ambiguous — did you mean one of: {names}?")

    resolved_id = chosen.get(id_field)
    if resolved_id in (None, ""):
        raise ActionError(f"{action.name}: matched item has no {id_field!r}")
    return {**args, into: str(resolved_id)}
