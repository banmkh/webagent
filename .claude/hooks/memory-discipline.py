#!/usr/bin/env python3
"""Memory-discipline guard hook.

Enforces docs/wiki/rules/memory-vs-wiki.md at write-time on the per-project
auto-memory store (~/.claude/projects/<slug>/memory/). The memory index
auto-loads every conversation, so drift there is paid for on every turn.

Wired in .claude/settings.json for both PreToolUse and PostToolUse on
Write|Edit|MultiEdit:
  - PreToolUse  : BLOCK creating a NEW feedback_*.md (rule-shaped feedback
                  belongs in docs/wiki/rules/, not auto-loaded memory).
                  Edits to existing files are allowed.
  - PostToolUse : WARN (non-blocking, fed back to the model) when the
                  shipped-milestone cap (3) is exceeded, MEMORY.md is over
                  budget, or a reference_*.md has grown multi-fact.

Exit codes (Claude Code hook contract):
  0 -> allow / no comment
  2 -> PreToolUse: block the call; PostToolUse: surface stderr to the model
"""
import json
import os
import sys

MEMORY_SIZE_BUDGET = 20_000   # bytes; load limit is ~24.4 KB, leave headroom
SHIPPED_CAP = 3               # hot project_m*-shipped.md entries
REFERENCE_SOFT_LIMIT = 900    # bytes; over this a reference is likely docs


def read_event():
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def is_memory_path(path: str) -> bool:
    norm = path.replace("\\", "/")
    return "/.claude/projects/" in norm and "/memory/" in norm


def main() -> int:
    event = read_event()
    tool_input = event.get("tool_input", {}) or {}
    path = tool_input.get("file_path", "") or ""
    if not path or not is_memory_path(path):
        return 0

    mem_dir = os.path.dirname(path)
    name = os.path.basename(path)
    phase = event.get("hook_event_name", "")

    if phase == "PreToolUse":
        # Block only the creation of a NEW feedback_*.md; allow edits.
        if name.startswith("feedback_") and not os.path.exists(path):
            sys.stderr.write(
                "BLOCKED by memory-discipline hook (docs/wiki/rules/memory-vs-wiki.md):\n"
                f"  Refusing to create a new rule-shaped feedback memory `{name}`.\n"
                "  Rule-shaped 'always/never X' feedback auto-loads every conversation.\n"
                "  Put it where it lazy-loads instead:\n"
                "    - project-wide rule  -> docs/wiki/rules/<slug>.md (or an existing rule page)\n"
                "    - stack-specific     -> the matching docs/wiki/skill-packs/<slug>.md\n"
                "    - a USER preference  -> memory/user_*.md (describes the user, not a rule)\n"
            )
            return 2
        return 0

    if phase == "PostToolUse":
        warnings = []
        try:
            shipped = [f for f in os.listdir(mem_dir)
                       if f.startswith("project_m") and f.endswith("-shipped.md")]
        except OSError:
            shipped = []
        if len(shipped) > SHIPPED_CAP:
            warnings.append(
                f"{len(shipped)} project_m*-shipped.md memories exceed the {SHIPPED_CAP}-entry cap. "
                "Promote the oldest to docs/wiki/history/milestone-log.md and delete them "
                "(per memory-vs-wiki.md 'Milestone memory lifecycle')."
            )
        try:
            mem_index = os.path.join(mem_dir, "MEMORY.md")
            if os.path.exists(mem_index) and os.path.getsize(mem_index) > MEMORY_SIZE_BUDGET:
                warnings.append(
                    f"MEMORY.md is {os.path.getsize(mem_index) // 1024} KB (budget ~{MEMORY_SIZE_BUDGET // 1024} KB; "
                    "auto-load limit ~24 KB). Drain migrated entries to the wiki and shorten index lines."
                )
        except OSError:
            pass
        if name.startswith("reference_"):
            try:
                if os.path.getsize(path) > REFERENCE_SOFT_LIMIT:
                    warnings.append(
                        f"reference_{name} looks multi-fact (> {REFERENCE_SOFT_LIMIT} B). If it names a "
                        "JSON shape / endpoint / config knob, it's documentation -> move it to the "
                        "feature's docs/wiki page and keep only a 1-line pointer here."
                    )
            except OSError:
                pass
        if warnings:
            sys.stderr.write("memory-discipline reminder (docs/wiki/rules/memory-vs-wiki.md):\n  - "
                             + "\n  - ".join(warnings) + "\n")
            return 2
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
