#!/usr/bin/env python3
"""Worktree write-guard hook.

Prevents the recurring /orchestrate "absolute-path leak": when the session CWD is
inside a git worktree (``.../.claude/worktrees/<slug>/``), the harness Write/Edit
tools still resolve a bare main-checkout absolute path (``/repo/docs/...``) to the
MAIN checkout rather than the worktree -- so doc/plan/code edits silently land on the
base branch instead of the feature branch. 14 recurrences PR #64 -> #140; prompt-level
instructions never hold (the doc-specialist and even the orchestrator self-generate
``/home/.../mavera/docs/...`` absolute paths).

Wired in .claude/settings.json as a PreToolUse hook on Write|Edit|MultiEdit. It BLOCKS
(exit 2) a write whose absolute ``file_path`` points into the main repo root but OUTSIDE
the active worktree, and tells the agent the corrected worktree path.

Design choices:
  - **Fail-open.** ANY error, missing field, or ambiguity -> exit 0 (allow). A guard bug
    must never break a legitimate write.
  - Only ABSOLUTE paths can leak; a relative path resolves under the worktree CWD and is
    always allowed.
  - Writes inside the active worktree, outside the repo entirely (/tmp,
    ~/.claude/projects/<slug>/memory), or into another worktree are all allowed.
  - Non-worktree sessions (CWD not under .claude/worktrees/) are never touched.

Exit codes (Claude Code hook contract):
  0 -> allow
  2 -> PreToolUse: block the call; stderr is surfaced to the model

See docs/wiki/rules/orchestrate-pipeline-lessons.md "Worktree Hygiene" and the memory
[[project_worktree-absolute-path-leak]].
"""
import json
import os
import sys

WORKTREE_MARKER = "/.claude/worktrees/"


def read_event():
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def worktree_root(cwd: str):
    """If cwd is inside a worktree, return its root (``<main>/.claude/worktrees/<slug>``).

    Returns None when cwd is not inside a worktree.
    """
    norm = (cwd or "").replace("\\", "/")
    idx = norm.find(WORKTREE_MARKER)
    if idx == -1:
        return None
    slug = norm[idx + len(WORKTREE_MARKER):].split("/", 1)[0]
    if not slug:
        return None
    return norm[:idx] + WORKTREE_MARKER + slug


def guard() -> int:
    event = read_event()
    if event.get("hook_event_name") != "PreToolUse":
        return 0

    tool_input = event.get("tool_input", {}) or {}
    path = (tool_input.get("file_path", "") or "").replace("\\", "/")
    if not path or not path.startswith("/"):
        # No path, or a relative path (resolves under the worktree CWD) -> safe.
        return 0

    wt_root = worktree_root(event.get("cwd") or os.getcwd())
    if not wt_root:
        # Not a worktree session -> nothing to guard.
        return 0

    main_root = wt_root.split(WORKTREE_MARKER, 1)[0]

    # Allowed: inside the active worktree.
    if path == wt_root or path.startswith(wt_root + "/"):
        return 0
    # Allowed: outside the repo entirely (/tmp, home memory store, etc.).
    if not path.startswith(main_root + "/"):
        return 0
    # Allowed: an explicit path into some OTHER worktree (intentional cross-worktree work).
    if WORKTREE_MARKER in path:
        return 0

    # Here: CWD is the worktree, but the write targets the main checkout -> LEAK.
    rel = path[len(main_root) + 1:]
    sys.stderr.write(
        "BLOCKED by worktree-write-guard "
        "(docs/wiki/rules/orchestrate-pipeline-lessons.md, Worktree Hygiene):\n"
        f"  Session CWD is the worktree:\n    {wt_root}\n"
        f"  but this write targets the MAIN checkout:\n    {path}\n"
        "  Absolute main-checkout paths leak edits onto the base branch instead of the\n"
        "  feature branch (the recurring /orchestrate doc-leak). Write to the worktree:\n"
        f"    {wt_root}/{rel}\n"
        "  or use a path relative to the worktree CWD.\n"
    )
    return 2


def main() -> int:
    try:
        return guard()
    except Exception:
        # Fail-open: a guard bug must never block a legitimate write.
        return 0


if __name__ == "__main__":
    sys.exit(main())
