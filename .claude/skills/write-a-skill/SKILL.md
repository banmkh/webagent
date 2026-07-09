---
name: write-a-skill
description: Author a new on-demand skill at `.claude/skills/<name>/SKILL.md`, a feature skill-pack at `helpdesk-vault/wiki/skill-packs/<slug>.md`, or a user-invoked slash command at `.claude/commands/<name>.md`. Walks through requirements gathering, drafting with correct frontmatter (description-as-router, ≤1024 chars), and review. Use when the user asks to "add a skill", "write a skill-pack", "create a slash command", or when a recurring workflow should be promoted from ad-hoc to durable.
---

# write-a-skill

Meta-skill. Invoke when adding to the project's skill / skill-pack / slash-command libraries.

## Pick the home

| You're authoring | Home | Activation |
|---|---|---|
| **On-demand workflow** (debug method, alignment ritual, output transformer) | `.claude/skills/<name>/SKILL.md` | Claude auto-loads when the `description` matches the task |
| **Per-feature domain bundle** (frontend conventions, DB migration rules, test framework setup) | `helpdesk-vault/wiki/skill-packs/<slug>.md` — or `<slug>/PACK.md` if >100 lines | Orchestrator injects via `REQUIRED READING` block per [[wiki/rules/feature-skill-packs]] |
| **User-invoked slash command** with `$ARGUMENTS` (like `/orchestrate`) | `.claude/commands/<name>.md` | Invoked explicitly by `/<name>` |

Rule of thumb: prefer skill > skill-pack > slash command, in order of how often the workflow should apply automatically.

## Process

### 1. Gather requirements
- Ask the user: what task domain? Who's the audience (orchestrator, subagent, user-typed)? Is this a recurring pattern or one-off?
- Scan the existing library (`.claude/skills/`, `helpdesk-vault/wiki/skill-packs/index.md`, `.claude/commands/`). If something similar exists, extend it — don't create a near-duplicate.

### 2. Draft

**The `description` frontmatter field is the only text Claude reads when deciding whether to load this.** Rules:
- Third person, capability-first.
- Pattern: `"<What it does>. Use when <triggers / contexts>."`
- ≤ 1024 characters.
- Be specific about triggers — vague descriptions never fire when they should.

Body: keep it focused, ≤ ~100 lines. Lead with the most important step. For skill-packs, follow the section structure at [[wiki/rules/feature-skill-packs#Pack body structure]] (Scope / Skills / Rules / Testing / Pitfalls / References).

### 3. Promote to directory only if needed
- If the main file exceeds ~100 lines, or you have examples / scripts / reference data that bloat the main body, promote to a directory: `<name>/SKILL.md` (or `<slug>/PACK.md`) plus `references/`, `examples/`, `scripts/`.
- Start single-file. Don't pre-build empty folders.

### 4. Register
- **Skills**: no manual registration; Claude auto-discovers from `.claude/skills/*/SKILL.md`. Update `CLAUDE.md` §11 if it's a notable addition.
- **Skill-packs**: add a line to `helpdesk-vault/wiki/skill-packs/index.md` under the appropriate category — copy the `description` field verbatim as the hint.
- **Slash commands**: no manual registration; Claude auto-discovers from `.claude/commands/*.md`.
- Append a short entry to `helpdesk-vault/log.md` for any of the above.

## Review checklist

Before declaring done:
- [ ] `description` opens with capability + has explicit "Use when [...]" triggers
- [ ] `description` ≤ 1024 chars, third-person, distinguishes from siblings
- [ ] Body ≤ ~100 lines (or promoted to directory with supporting files)
- [ ] No duplicated content from sibling skills / packs / rules — link instead
- [ ] Examples are concrete (real commands, real file paths) — not "do this thing"
- [ ] Indexed (for packs) and logged in `helpdesk-vault/log.md`

## Related
- [[wiki/rules/feature-skill-packs|Feature Skill Packs Protocol]]
- `.claude/skills/grill-me/SKILL.md` — useful for step 1 when the brief is fuzzy

## Adapted from
[mattpocock/skills `/write-a-skill`](https://github.com/mattpocock/skills/tree/main/skills/productivity/write-a-skill) — extended to cover all three of our authoring homes (skills, skill-packs, commands).
