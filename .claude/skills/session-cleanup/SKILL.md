---
name: session-cleanup
description: Produce a structured Session Report (Completed / Missed-Deferred / Learnings Saved / New Skills-Rules / Doc Updates / Worktree Status / Next Session Recommendations) at the end of an /orchestrate run or whenever the user asks for one. Use when /orchestrate's final step fires, when the user says "session report", "wrap up", "what did we do", "summarize this session", or invokes `/session-cleanup` / `/wrap-up` explicitly.
---

# session-cleanup

End-of-session retrospective. Always uses the canonical Session Report format below — do not improvise different sections per invocation.

## When to invoke

- **Automatic:** as the final step of `/orchestrate` (after COMMIT), driven by [`.claude/commands/orchestrate.md`](../../commands/orchestrate.md).
- **On demand:** the user says "session report", "wrap up", "summarize this session", "what did we do", or invokes `/session-cleanup` directly.

If neither applies (e.g., quick Q&A with no meaningful artifacts), don't run — silence is correct.

## Canonical template

Output exactly this skeleton, filled with concrete content. Keep each bullet to one line where possible. Empty section → write `- _none_` rather than dropping the heading.

```markdown
## Session Report

### Completed
- [x] What was done

### Missed / Deferred
- [ ] What was skipped and why

### Learnings Saved
- **Saved this session:** [file.md] (essential|moderately essential) — one-line summary
- **Awaiting your call (unnecessary):** [candidate] — proposed type; kept out unless you say otherwise

### New Skills / Rules
- [skill/rule name] — [what it does]

### Doc Updates
- [doc path] — [what changed]

### Worktree Status
- Path: [path]
- Branch: [branch]
- Status: [keep / ready to clean up]

### Next Session Recommendations
- [What to start with next time]
```

## How to fill each section

1. **Completed** — every shipped task / artifact. Cite paths (`file:line` or `path/to/file`). Not "what I worked on" — what is *done*.
2. **Missed / Deferred** — every TODO surfaced in the session that did not ship, with a one-line reason (`deferred — stack not yet committed`, `out of scope — flagged for next pass`).
3. **Learnings Saved** — triage every candidate the session revealed (anything that fits a memory type: user / feedback / project / reference) into **three levels**, then act on each level automatically:
   - **Essential** — durable, high-impact (recurring pitfalls, user workflow rules, in-flight project constraints). **Save without asking.**
   - **Moderately essential** — useful but narrower (a handy command flag, a one-off reference). **Save without asking.**
   - **Unnecessary** — marginal, transient, or likely-noise. **Do NOT save; list these and ask the user** whether to keep any.
   Saving means: write the memory file (update an existing file if it already covers the topic — never duplicate) + add a one-line index entry to `MEMORY.md`. List what was saved (file name + one-line summary + level) under "Saved this session"; list only the Unnecessary candidates under "Awaiting your call".
   - **NOT a memory candidate — shipped-milestone records.** A milestone that shipped this session ("M5e.11 done, delivered X") is **not** saved to the auto-memory store. Its record is written directly to `helpdesk-vault/wiki/history/milestone-log.md` on the **same feature PR** during the DOCUMENT step (write-through), per [[wiki/rules/memory-vs-wiki]]. Do not create a `project_m<N>-shipped.md` memory and do not open a separate promotion PR. Under "Learnings Saved", note the milestone-log entry as a Doc Update, not a memory save.
4. **New Skills / Rules** — anything added to `.claude/skills/`, `.claude/commands/`, `helpdesk-vault/wiki/rules/`, or `helpdesk-vault/wiki/skill-packs/` this session. Format: `skill-name — what it does, where it lives`.
5. **Doc Updates** — every file under `helpdesk-vault/` and every `CLAUDE.md` edit. One line per file with the gist of the change. Reference the `helpdesk-vault/log.md` entry if one was appended.
6. **Worktree Status** — output of `git worktree list` filtered to the current worktree:
   - Path: absolute path
   - Branch: branch name
   - Status: `keep` (work in progress), `ready to clean up` (merged + idle), or `dirty` (uncommitted changes — flag explicitly)
7. **Next Session Recommendations** — concrete next actions, not vague suggestions. Prefer: "run `/orchestrate bugfix '<X>'`", "review the deferred item about Y", "create skill-pack `frontend-react` before the first frontend feature".

## Rules

- **Cite, don't paraphrase.** Every Completed / Doc Updates entry should be verifiable from `git status` / `git log` / `git diff`.
- **Triage, then auto-save the worthy.** Sort candidates into essential / moderately essential / unnecessary. Save essential + moderately essential WITHOUT asking (write the file + `MEMORY.md` line). Only **unnecessary** candidates need a user decision — list them and ask. Updating an existing memory beats creating a near-duplicate; delete memories proven wrong.
- **Do not duplicate `helpdesk-vault/log.md`.** The log already captures durable doc work; the Session Report is a snapshot of *this* session and may overlap with log entries, which is fine — but link rather than re-narrate.
- **Empty is honest.** If nothing changed in a section, write `- _none_`. Don't pad.
- **Short.** Target ≤ 40 lines of output. If you're tempted to write paragraphs, you're doing it wrong.

## Final reply

After producing the report, end with one line. If any **unnecessary** candidates were listed, ask: `Reply with which of the unnecessary candidates to keep (e.g., "keep 1"), or say "done" to close.` If everything worth saving was already auto-saved and nothing is awaiting a call, just say `done.`.

## Related
- `.claude/commands/orchestrate.md` — pipeline step 11 calls this skill.
- `.claude/skills/handoff/SKILL.md` — use *instead* when the next session is a different agent or a new context window; use this skill when the session is wrapping up at a natural pause.
