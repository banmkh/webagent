#!/usr/bin/env python3
"""Build the steam-clone manifests deterministically.

Emits two files per run:
  - manifests/steamclone-social.actions.json — endpoint-shaped (ADR-0002/0003
    contract): real methods/paths/resolve blocks, used pre-gateway.
  - manifests/steamclone-tools.actions.json — gateway-shaped (ADR-0004): every
    action is POST /api/copilot/tools/<name> with all args in the JSON body;
    no real endpoints, no resolve blocks. The steam-clone tool gateway is the
    single execution authority; title/username resolution happens inside its
    tool functions.

Wraps derive_manifest.py's derive() (imported by path, not invoked as a
package — this directory has no __init__.py) with the three manual steps
that turn the pure derivation into the manifest actually shipped:

  1. Drop the ADR-0003 denylist (DM content surfaces + other unreviewed
     social writes the deriver *could* emit but must not: see
     docs/adr/0003-hand-authored-social-actions.md in the steam-clone repo).
  2. Append the hand-authored entries in manifests/steamclone-social.hand.json
     — actions the deriver structurally cannot produce because they path-param
     on a non-game id (user_id) that only a username resolver can safely
     handle, and the deriver has no such resolver (see ADR-0003).
  3. Apply the update_social_profile override: the deriver's generic
     "(requires role: ...)" suffix is dropped, and is_public is stripped from
     args/body even if a future ai-actions.json edit reintroduces it — is_public
     is a privacy control, never copilot-writable.

Usage:
  python scripts/build_steamclone_manifest.py <ai-actions.json>
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent

# ADR-0003: DM content surfaces + other social write actions not yet reviewed
# for chat exposure. Mirrors tests/test_action_manifest_contract.py's
# _DENIED_ACTION_NAMES in the steam-clone repo.
_DENYLIST = {
    "list_dms",
    "send_dm",
    "react_to_post",
    "comment_on_post",
    "share_post",
    "create_promotion",
}

_UPDATE_SOCIAL_PROFILE_DESCRIPTION = (
    "Edit your own display name, bio, and avatar URL. Visibility (is_public) "
    "is a privacy control and cannot be changed with a copilot-scoped token (403)."
)


def _load_derive_module():
    spec = importlib.util.spec_from_file_location(
        "derive_manifest", HERE / "derive_manifest.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _apply_update_social_profile_override(actions: list[dict]) -> None:
    for a in actions:
        if a["name"] != "update_social_profile":
            continue
        a["description"] = _UPDATE_SOCIAL_PROFILE_DESCRIPTION
        a["args"] = [arg for arg in a["args"] if arg["name"] != "is_public"]
        if a.get("body"):
            a["body"].pop("is_public", None)


def build(source_path: Path, hand_path: Path) -> dict:
    derive_manifest = _load_derive_module()
    src = json.loads(source_path.read_text(encoding="utf-8"))
    derived, _skipped = derive_manifest.derive(src)

    actions = [a for a in derived["actions"] if a["name"] not in _DENYLIST]

    hand = json.loads(hand_path.read_text(encoding="utf-8"))
    actions.extend(hand["actions"])

    _apply_update_social_profile_override(actions)

    return {"version": 1, "actions": actions}


_GATEWAY_PATH_PREFIX = "/api/copilot/tools/"

# Endpoint-shaped fields that must NOT leak into the gateway manifest.
_GATEWAY_DROPPED_FIELDS = ("method", "path", "body", "resolve")

# Tools the m2.3 gateway registry does not implement (steam-clone side dropped
# them); keep the planner catalog 1:1 with call_tool so it never plans a dead pick.
# Only used on the legacy ai-actions.json path — the registry path is 1:1 by construction.
_GATEWAY_DENYLIST = {"whoami"}


def from_registry(reg: dict) -> dict:
    """Build the gateway manifest from the steam-clone registry export
    (backend/app/copilot_tools/manifest.generated.json — the canonical,
    drift-tested catalog since m2.3 retired ai-actions.json).

    Their shape: {tool_count, version, tools:[{name, description, sensitivity,
    roles, consequences, input_schema (JSON-Schema)}]} — endpoint-free already;
    we map input_schema properties to the loader's arg list and add the uniform
    gateway path. Any *_id property the host exposes in its own input_schema is
    marked resource:true (the host owns that opt-in; identity ids stay
    hard-denied by the loader regardless).
    """
    actions = []
    for t in reg["tools"]:
        schema = t.get("input_schema") or {}
        required = set(schema.get("required", []))
        args = []
        for pname, prop in (schema.get("properties") or {}).items():
            arg = {
                "name": pname,
                "required": pname in required,
                "description": prop.get("description") or prop.get("title", ""),
            }
            enum = prop.get("enum") or next(
                (b.get("enum") for b in prop.get("anyOf", []) if isinstance(b, dict) and b.get("enum")), None
            )
            if enum and all(isinstance(v, str) for v in enum):
                arg["enum"] = list(enum)  # host Literal → closed set (rendered + enforced planner-side)
            if pname.endswith("_id"):
                arg["resource"] = True
            args.append(arg)
        g = {
            "name": t["name"],
            "description": t["description"],
            "sensitivity": t["sensitivity"],
            "method": "POST",
            "path": _GATEWAY_PATH_PREFIX + t["name"],
        }
        if t.get("roles"):
            g["roles"] = t["roles"]
        g["args"] = args
        if args:
            g["body"] = {a["name"]: "{" + a["name"] + "}" for a in args}
        g["consequences"] = t.get("consequences", [])
        actions.append(g)
    return {"version": 1, "actions": actions}


def to_gateway(manifest: dict) -> dict:
    """Re-shape an endpoint-shaped manifest into the tool-gateway contract.

    Every action becomes POST /api/copilot/tools/<name>; declared args are the
    LLM-facing surface and all travel in the JSON body (the manifest loader
    drops absent optional args from single-placeholder body keys). resolve
    blocks disappear — the gateway's tool functions own id resolution.
    """
    actions = []
    for a in manifest["actions"]:
        if a["name"] in _GATEWAY_DENYLIST:
            continue
        g = {
            "name": a["name"],
            "description": a["description"],
            "sensitivity": a["sensitivity"],
            "method": "POST",
            "path": _GATEWAY_PATH_PREFIX + a["name"],
        }
        if a.get("roles"):
            g["roles"] = a["roles"]
        g["args"] = a.get("args", [])
        if g["args"]:
            g["body"] = {arg["name"]: "{" + arg["name"] + "}" for arg in g["args"]}
        g["consequences"] = a.get("consequences", [])
        assert not any(k in g for k in ("resolve",))
        actions.append(g)
    return {"version": 1, "actions": actions}


def _write(manifest: dict, out_path: str, label: str) -> None:
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"built {len(manifest['actions'])} {label} actions -> {out_path}")
    for a in manifest["actions"]:
        r = " (resolve)" if "resolve" in a else ""
        print(f"  + {a['name']:22} {a['sensitivity']}  {a['method']:6} {a['path']}{r}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "source",
        help="catalog source: the registry export manifest.generated.json "
        "(canonical, default mode) or a legacy ai-actions.json (--legacy)",
    )
    ap.add_argument(
        "--legacy",
        action="store_true",
        help="treat source as ai-actions.json and also rebuild the endpoint-shaped "
        "social manifest (pre-gateway rollback path)",
    )
    ap.add_argument(
        "--hand",
        default=str(REPO_ROOT / "manifests" / "steamclone-social.hand.json"),
    )
    ap.add_argument(
        "-o", "--out",
        default=str(REPO_ROOT / "manifests" / "steamclone-social.actions.json"),
    )
    ap.add_argument(
        "--tools-out",
        default=str(REPO_ROOT / "manifests" / "steamclone-tools.actions.json"),
        help="gateway-shaped manifest output; pass empty string to skip",
    )
    args = ap.parse_args()

    if args.legacy:
        manifest = build(Path(args.source), Path(args.hand))
        _write(manifest, args.out, "endpoint-shaped")
        if args.tools_out:
            _write(to_gateway(manifest), args.tools_out, "gateway-shaped (from legacy ai-actions)")
        return 0

    reg = json.loads(Path(args.source).read_text(encoding="utf-8"))
    _write(from_registry(reg), args.tools_out, "gateway-shaped (from registry)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
