---
name: handoff
description: Compact the current conversation into a handoff document at `/tmp/handoff-<id>.md` so the next agent or session can pick up without re-deriving context. References existing artifacts (plans, reviewer reports, wiki pages) rather than duplicating them. Use when the user says "/handoff", "compact this for the next session", "wrap up and hand off", or when conversation context is approaching the compaction window.
---

# handoff

Generate a handoff doc so the next agent — or the user's next session — can resume work without re-reading the entire conversation.

## When to invoke

- The user explicitly asks for a handoff.
- A long task has reached a natural pause (gate, end of phase, user stepping away).
- Conversation context is nearing the compaction window and you want a durable summary outside the prompt.

## Procedure

### 1. Pick the path

```
mktemp -t handoff-XXXXXX.md
```

Result: `/tmp/handoff-abc123.md`. If the user supplies a path or topic via arguments, use that instead.

### 2. Read existing artifacts first

Before writing, identify what the handoff should **link to, not duplicate**:
- Approved Task Template (in conversation or pinned).
- Architect's plan (inline in conversation or persisted by the orchestrator).
- Reviewer / QA / evaluator reports at `/tmp/design_pattern_review.md`, `/tmp/code_review.md`, `/tmp/security_review.md`, `/tmp/qa_report.md`, `/tmp/evaluation.md`.
- New / changed wiki pages under `helpdesk-vault/wiki/` and the matching entry in `helpdesk-vault/log.md`.
- Open PR / branch, if any.

### 3. Write the handoff doc

Structure:

```markdown
---
type: handoff
created: <ISO timestamp>
task: <one-line task identifier>
---

# Handoff — <task name>

## Status
One paragraph: where the work is, what's done, what's next.

## Decisions made this session
- <Q> → <A> — *cited in <conversation point / wiki page>*

## Artifacts (links, not copies)
- Plan: <path or "inline above">
- Reviewer reports: <paths>
- Changed files: <list>
- Wiki updates: <pages> (logged at `helpdesk-vault/log.md`)

## Open questions / blockers
- <bullet> — what's needed to resolve

## Recommended next actions
- Skill to invoke: `<name>` — why
- Subagent to run: `<name>` — why
- User input needed before continuing: <bullet>
```

### 4. Don't duplicate

The handoff is a **pointer document**. If a plan exists, link to it. If a reviewer report exists, link to it. Only write content that isn't already captured somewhere durable.

### 5. Final reply

After writing, tell the user the path in one line. Don't paste the doc back into chat.

## Anti-patterns

- **Don't dump the whole transcript.** Summary > transcript.
- **Don't repeat plan content.** Reference it.
- **Don't include secrets or tokens.** Sanitise any captured shell output.
- **Don't write to git-tracked locations** (`helpdesk-vault/`, `.claude/`) unless the user wants the handoff committed. `/tmp/` is the default for ephemeral handoffs.

## Related
- `.claude/agents/*` — the subagent roster you may recommend in "Recommended next actions".
- `.claude/commands/orchestrate.md` — if the next session should pick up at a pipeline stage.

## Adapted from
[mattpocock/skills `/handoff`](https://github.com/mattpocock/skills/tree/main/skills/productivity/handoff) — kept the pointer-not-duplicator philosophy; integrated our reviewer-report file paths and orchestrator-pipeline vocabulary.
