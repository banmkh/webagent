#!/usr/bin/env python3
"""Derive the co-pilot action manifest from a host's published `ai-actions.json`.

The embedding site (steam-clone) publishes a rich, self-describing action
catalog at /help/ai-actions.json. Rather than hand-maintain a parallel manifest,
the OPERATOR ingests that file at build/deploy time and transforms it into the
co-pilot's manifest schema (see docs: wiki/concepts/host-actions). This preserves
the security boundary: the manifest is operator-vetted config, never read live
from the untrusted page.

Mapping:
  - sensitivity: confirm==true -> L3; else side_effects present -> L2; else L1
  - body fields + query params  -> args
  - {game_id} path param        -> a `title` arg + a resolve block (title->id via
                                   GET /api/games/?search=), so the LLM never
                                   supplies an id
  - consequences: derived from side_effects for confirm/write actions

Skipped (with reasons logged): auth/infra/telemetry/file-upload actions, and any
action whose path/body carries an id we cannot safely resolve
(user_id/post_id/conversation_id) — those need a username/thread resolver (future).

Usage:
  python scripts/derive_manifest.py <ai-actions.json> [-o manifests/steamclone.actions.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys

# Actions that are not chat-actionable through the co-pilot.
_SKIP_IDS = {
    "register", "login",      # auth flows (the host handles sign-in)
    "health",                 # infra
    "download_file",          # internal token-based fetch
    "record_interaction",     # telemetry
    "upload_game_file",       # binary file upload (not doable from chat)
}

# Path params we can resolve from a user-supplied value.
_RESOLVABLE = {"game_id"}
# Ids we cannot safely obtain from an LLM (identity or no lookup source) -> skip action.
_BLOCKING_IDS = {"user_id", "post_id", "conversation_id"}

_GAME_RESOLVE = {
    "from": "title", "into": "game_id", "method": "GET",
    "path": "/api/games/?search={title}", "list_key": "items",
    "match_field": "title", "id_field": "id",
}

# side_effect token -> human consequence line (for L2/L3 confirm cards).
_CONSEQUENCE = {
    "spends_money": "Charge your wallet balance",
    "credits_wallet": "Add funds to your wallet",
    "creates_ownership": "Add the game to your library",
    "deletes_game": "Permanently delete the game",
    "deletes_file": "Delete the uploaded game file",
    "destructive": "This cannot be undone",
    "bans_user": "Ban the user",
    "creates_account": "Create a new account",
    "updates_profile": "Update your profile",
    "creates_game": "Create a new game listing",
    "updates_game": "Update the game",
    "creates_keys": "Generate activation keys",
    "publishes_game": "Publish the game to the store",
}

_PATH_PARAM_RE = re.compile(r"\{(\w+)\}")


def _sensitivity(action: dict) -> str:
    if action.get("confirm"):
        return "L3"
    return "L2" if action.get("side_effects") else "L1"


def _is_id(name: str) -> bool:
    return name in {"id", "user_id", "org_id", "session_id", "account_id", "tenant_id"} or name.endswith("_id")


def _convert(action: dict) -> tuple[dict | None, str]:
    """Return (manifest_action, '') or (None, skip_reason)."""
    aid = action["id"]
    path = action["path"]
    path_params = set(_PATH_PARAM_RE.findall(path))

    blocking = path_params & _BLOCKING_IDS
    if blocking:
        return None, f"unresolvable path id(s): {', '.join(sorted(blocking))}"
    unknown_ids = {p for p in path_params if _is_id(p) and p not in _RESOLVABLE}
    if unknown_ids:
        return None, f"unhandled path id(s): {', '.join(sorted(unknown_ids))}"

    args: list[dict] = []
    resolve = None
    out_path = path

    # {game_id} -> title arg + resolve
    if "game_id" in path_params:
        args.append({"name": "title", "required": True,
                     "description": "The title of the game (resolved to its id server-side)"})
        resolve = dict(_GAME_RESOLVE)

    # query params -> args, appended to the path as a query string. Only STRING
    # query params: an optional int (page/size/limit) left empty renders as
    # `page=` which 422s a typed backend param — let those fall to server defaults.
    query = [p for p in action.get("params", [])
             if p.get("in") == "query" and p.get("type") == "string"]
    if query:
        qs = "&".join(f"{p['name']}={{{p['name']}}}" for p in query)
        sep = "&" if "?" in out_path else "?"
        out_path = f"{out_path}{sep}{qs}"
        for p in query:
            if _is_id(p["name"]):
                return None, f"query id not allowed: {p['name']}"
            args.append({"name": p["name"], "required": bool(p.get("required")),
                         "description": p.get("description", "")})

    # body fields -> args + a body template
    body_tmpl: dict | None = None
    body = action.get("body") or {}
    if body:
        body_tmpl = {}
        for name, spec in body.items():
            if _is_id(name):
                return None, f"body id not allowed: {name}"
            args.append({"name": name, "required": bool(spec.get("required")),
                         "description": spec.get("description", "")})
            body_tmpl[name] = f"{{{name}}}"

    # A resolve `from` arg (e.g. title) that also appears as a body/query field
    # would mean one name with two jobs (which game vs. the new value) — skip it.
    names = [a["name"] for a in args]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        return None, f"arg name collision (resolve vs body): {', '.join(sorted(dupes))}"

    consequences: list[str] = []
    if action.get("confirm") or action.get("side_effects"):
        for se in action.get("side_effects", []):
            if se in _CONSEQUENCE:
                consequences.append(_CONSEQUENCE[se])
        if not consequences:
            consequences.append(action.get("title", aid))

    role_list = [r for r in action.get("role", []) if r != "public"]
    roles = ", ".join(role_list)
    desc = action.get("description", action.get("title", aid))
    if roles:
        desc = f"{desc} (requires role: {roles})"

    out: dict = {
        "name": aid,
        "description": desc,
        "sensitivity": _sensitivity(action),
        "method": action["method"],
        "path": out_path,
    }
    # Enforced server-side (plan_node/run_confirm) against the verified JWT roles.
    if role_list and action.get("auth_required"):
        out["roles"] = role_list
    out["args"] = args
    if resolve:
        out["resolve"] = resolve
    if body_tmpl:
        out["body"] = body_tmpl
    out["consequences"] = consequences
    return out, ""


def derive(src: dict) -> tuple[dict, list[tuple[str, str]]]:
    actions, skipped = [], []
    for a in src.get("actions", []):
        aid = a["id"]
        if aid in _SKIP_IDS:
            skipped.append((aid, "not chat-actionable (skip list)"))
            continue
        conv, reason = _convert(a)
        if conv is None:
            skipped.append((aid, reason))
        else:
            actions.append(conv)
    return {"version": 1, "actions": actions}, skipped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="path to the host's ai-actions.json")
    ap.add_argument("-o", "--out", default="manifests/steamclone.actions.json")
    args = ap.parse_args()

    src = json.load(open(args.source, encoding="utf-8"))
    manifest, skipped = derive(src)

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")

    print(f"derived {len(manifest['actions'])} actions -> {args.out}")
    for a in manifest["actions"]:
        r = " (resolve title->id)" if "resolve" in a else ""
        print(f"  + {a['name']:22} {a['sensitivity']}  {a['method']:6} {a['path']}{r}")
    print(f"\nskipped {len(skipped)}:")
    for aid, reason in skipped:
        print(f"  - {aid:22} {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
