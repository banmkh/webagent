---
name: orchestrate
description: "Run a multi-agent pipeline for features, bugfixes, or refactors with user-approval gates (or Opus 4.8 agent-gated reviews in autonomous mode) and a bounded evaluator loop. Usage: /orchestrate [workflow] [description] [auto] — workflow: feature|bugfix|refactor|custom"
---

> **Adapted for the standalone `helpdesk` repo (ported from mavera).** This repo has no
> `helpdesk-vault/wiki/`, no skill-packs, and no `dev` integration branch. Differences from the original:
> worktrees branch off `origin/main`; the wiki-first exploration + skill-pack steps are optional —
> explorers fall back to `helpdesk-vault/` and code; `helpdesk-vault/plans/<slug>.md` replaces the milestone
> `helpdesk-vault/plans/m<N>/` convention; there is no `deploy` command. Pipeline stages, gates, agent
> roster, and the reviewer-report contract are unchanged.

# Orchestrate Multi-Agent Pipeline

Run a structured multi-agent pipeline with two user-approval gates (scope + plan) and a bounded evaluator-optimizer loop. The two human gates (plus the exit-worktree choice) can be delegated to an Opus 4.8 decision agent via [autonomous mode](#autonomous-mode-agent-gated-reviews) for unattended runs. Adapted from the Astery Engine `/orchestrate` skill; see [[wiki/concepts/multi-agent-orchestration-pipeline]] for the pattern this implements and [[wiki/sources/orchestrate-skill]] for what was deliberately dropped.

## Arguments

`$ARGUMENTS` — `[workflow] [description]`
- `workflow`: `feature` | `bugfix` | `refactor` | `custom`
- `description`: what to build, fix, or restructure
- `auto` (optional token, anywhere in `$ARGUMENTS`) — run in **autonomous mode** (see below). Equivalent to a `/goal` directive that says to replace user reviews with an agent.

## Autonomous mode (agent-gated reviews)

By default every `⏸ USER REVIEW` gate below blocks on a human. In **autonomous mode** the human at each gate is replaced by a fresh **Opus 4.8 decision agent** that renders a binding verdict, so the whole pipeline runs end-to-end without pausing. Use it for unattended milestone slices (a `/goal` run) where a fast, rigorous stand-in is acceptable.

**Activation.** Autonomous mode is on when ANY of these hold; otherwise gates stay human (the default):
- a `/goal` (session Stop-hook) directive instructs replacing user reviews with an agent, or
- the literal token `auto` appears in `$ARGUMENTS`, or
- the user explicitly says to self-drive / make all decisions via an agent.

**Which gates are replaced.** Every `⏸ USER REVIEW` in the workflow diagrams + the three named gates:
1. **Step 0 — Task Template** (scope contract)
2. **Step 3 — PLAN** (architect implementation spec)
3. **Penultimate — Exit Worktree** (keep / remove)

The pipeline's own hard gates (PARALLEL REVIEW, SECURITY, QA, EVALUATE) are **already agent-run** and unchanged — autonomous mode only swaps the *human* gates.

**Decision-agent contract (apply at each replaced gate).** Spawn a NEW agent per gate (zero shared context → unbiased) via the Agent tool with `subagent_type: general-purpose`, `model: opus`. The prompt MUST:
- State it is the **binding decision authority** standing in for the human at this specific gate; its verdict is final and acted on with no further human input.
- Hand it the artifact to ratify (the filled Task Template / the saved architect plan / the keep-vs-remove situation) AND explicit pointers to the ground-truth files it must verify against — instruct it to check claims against real code, not rubber-stamp.
- Demand a STRICT output:
  - Scope + PLAN gates → `VERDICT: APPROVED | APPROVED WITH EDITS | REJECTED` + numbered **required edits** (each an exact change to a named template/plan section) + ≤8-bullet rationale citing `file:line`.
  - Exit Worktree gate → `VERDICT: KEEP | REMOVE` + ≤3-bullet rationale.
- Forbid it from writing/editing files — read-only verdict.

**Acting on the verdict (orchestrator):**
- **APPROVED** → proceed to the next step.
- **APPROVED WITH EDITS** → fold every required edit into the artifact (Task Template or saved plan file) BEFORE proceeding; no re-ratification needed when the edits are concrete and mechanical. Record that the edits came from the gate agent.
- **REJECTED** → revise the artifact addressing the agent's reasons, then re-submit to a fresh decision agent. **Bounded: max 3 reject→revise cycles**, then escalate to a real human prompt.
- **KEEP / REMOVE** → call `ExitWorktree action:<verdict>` accordingly.

**Escalation.** If a decision agent flags genuine ambiguity that is the user's to resolve (a product/scope call it cannot make from code + brief), it returns `REJECTED — needs human` and the orchestrator falls back to the normal human gate for that decision only. Autonomous mode never bypasses the SECURITY gate or the bounded EVALUATE loop.

> Reference run: M6.7.4 (PR #358) executed every gate this way; the PLAN-gate agent caught a compile-breaker the architect missed — evidence that the stand-in does real verification, not rubber-stamping.

## Step 0 — Task Template Gate (mandatory, pre-pipeline)

**Before any other step runs** for `feature` / `bugfix` / `refactor`, fill out the Development Task Template below and present it to the user. Do **not** launch any subagent until the user replies with explicit approval (✅ / "approved" / "go"). If the user edits the template, re-present the revised version and wait again.

> **Autonomous mode:** instead of presenting to the user, hand the filled template to a fresh Opus 4.8 decision agent per the [Decision-agent contract](#autonomous-mode-agent-gated-reviews); fold any `APPROVED WITH EDITS` changes into the template, then proceed without pausing.

Purpose: lock scope, target files, and acceptance criteria before spending agent cycles. The template is a **scope contract**; the architect's later plan is an **implementation contract**. They are distinct gates — do not collapse them.

### How to fill the template

1. Parse `$ARGUMENTS` for the goal.
2. **For `bugfix` only — wire-first triage** when applicable. If the report describes a downstream symptom (UI shows nothing, "X failed", wrong data displayed) AND a live system is reachable, inspect the actual response envelope (curl output, network tab paste, server logs) BEFORE proposing target files. The visible symptom is downstream; the envelope tells you which layer the bug lives in. Skip only when the system is unreachable, the bug is purely static rendering, or the user already pasted the response.
3. Do **light recon only** — read `helpdesk-vault/index.md` + at most 2–3 relevant wiki pages to propose realistic target files. Also skim `helpdesk-vault/wiki/skill-packs/index.md` to propose a `📚 Required Skill Packs` list. Do **not** launch the explorer subagent yet.
4. Fill every section. If unknown, write `TBD — needs user input` rather than guessing silently.
5. **If the resulting template has ≥3 `TBD` sections** OR the user explicitly asks to "grill" / "stress-test" the scope, invoke the **`grill-me` skill** before presenting — sequential single-question prompts via `AskUserQuestion` close the gaps efficiently. Skip when the brief is already concrete.
6. Present the template in a code block. End with: `Reply "approved" to proceed, or edit any section.`
7. On approval → run the numbered workflow below.
8. On edits → update the template, re-present, wait again.

### Template

```markdown
# Development Task: [Name]

## 🎯 Goal
[1-3 sentences — primary objective]

## 🛠️ Scope & Constraints
- **Surface area:** [what files/areas this touches]
- **Must not change:** [invariants, public APIs, visible behavior]
- **Dependencies:** [allowed to add libs? y/n + which]
- **Target Files:**
  - `path/to/file1`
  - `path/to/file2`
  - Note: touching files outside this list requires a written justification in the final Change Log.

## 📚 Required Skill Packs
Wiki packs to inject into each subagent's prompt for this task — pick from `helpdesk-vault/wiki/skill-packs/index.md`. Protocol: [[wiki/rules/feature-skill-packs]].
- `helpdesk-vault/wiki/skill-packs/<pack>.md` — why it applies
- (or) `none` — for wiki/docs-only changes or genuinely cross-cutting work
- **Missing-but-needed packs:** list them here; the architect's plan will include a bootstrap step (or queue them as a follow-up).

## ✅ Acceptance Criteria
- **Functional:** [observable behavior]
- **Quality:** [tests pass, lint clean, no regressions]
- **Testing:** [existing tests pass + new tests for: X, Y]

## 🚀 Pre-Submission Checklist (filled before COMMIT)
- [ ] **Test Results:** all existing + new tests green
- [ ] **Change Log:** concise diff summary (what + why) per touched file
- [ ] **Limitations:** anything not verified
```

### Skip rules

- `custom` workflow: template is optional — user supplies an explicit agent chain, already scoped.
- Tiny changes (typo fix, one-line config): say you're skipping the template and proceed directly; user can still intervene.

---

## Step 0.5 — Worktree Setup (mandatory for feature/bugfix/refactor)

After the Task Template is approved, isolate the run in a git worktree so parallel `/orchestrate` invocations (or follow-up reviews on the previous feature) do not collide with active work in the main checkout.

### How to set up

1. **Pick a slug** matching the architect plan filename — e.g., `m1.3-page-console`, `bug-token-refresh`. Lowercase, kebab-case, ≤32 chars. Reuse the slug for the branch, the worktree path, and the plan file so they cross-reference cleanly.
2. **Fetch, then branch from `origin/main`** (project's integration branch per CLAUDE.md §8) using an explicit `git worktree add` so the base ref is unambiguous. **Fetch first** — branching off the local `dev` ref instead of `origin/main` is the #1 cause of avoidable merge conflicts at COMMIT time: another `/orchestrate` run's PR may have merged into `origin/main` since this checkout last pulled, and if it touched the same shared files (workspace `package.json`, lockfile, `helpdesk-vault/index.md`, `helpdesk-vault/log.md`) your branch base is stale and will conflict. Branching from `origin/main` (not local `dev`, not `worktree.baseRef` which defaults to `origin/main`) eliminates this:
   ```bash
   git fetch origin
   git worktree add .claude/worktrees/<slug> -b feature/<slug> origin/main
   ```
   For `bugfix`, name the branch `fix/<slug>`; for `refactor`, `refactor/<slug>`.
3. **Mirror the user's permission allow-list into the worktree.** `.claude/settings.local.json` is gitignored, so a fresh worktree has no copy of it — subagents spawned inside the worktree would hit a permission prompt for every Bash/Agent call. Copy it explicitly:
   ```bash
   cp .claude/settings.local.json .claude/worktrees/<slug>/.claude/settings.local.json 2>/dev/null || true
   ```
   The `|| true` makes the line idempotent if the file doesn't exist yet. The worktree's copy is per-run and disposable — see [Penultimate step — Exit Worktree](#penultimate-step--exit-worktree-mandatory-when-step-05-ran) for why we never sync it back.
4. **Enter the worktree** via the `EnterWorktree` tool with `path: .claude/worktrees/<slug>`. All subsequent pipeline steps run inside it — agent subprocesses inherit the new CWD *and* the copied `settings.local.json`, so subagents have the same permissions you do; `helpdesk-vault/plans/...`, `helpdesk-vault/wiki/...`, and code edits all resolve to the worktree's copy and land on the feature branch.
5. **Create the per-run reports directory** so reviewer / QA / evaluator outputs do not collide with any other `/orchestrate` run on the same host:
   ```bash
   mkdir -p /tmp/orchestrate/<slug>
   ```
   This directory is the `REVIEW_DIR` passed to every reviewer / QA / evaluator / doc-specialist subagent prompt (see "Reviewer report files" below).
6. **If the worktree path already exists** (resuming a stalled run): skip the `git fetch` + `git worktree add` and just `EnterWorktree path: .claude/worktrees/<slug>` (the cp from Step 3 is still safe to re-run). If the branch exists but the path was removed, drop `-b` and use `git worktree add .claude/worktrees/<slug> feature/<slug>` then re-run the cp. Re-run `mkdir -p` either way (idempotent).

### Skip rules

- `custom` workflow: optional — user-driven chain.
- Tiny changes (typo, one-line config): explain you're skipping the worktree and operate in the main checkout. Still create `/tmp/orchestrate/<slug>/` (or fall back to `/tmp/`) so the run is still parallel-safe. Confirm before pushing.

### Parallel-safe by design

Every reviewer / QA / evaluator subagent writes to a path inside `/tmp/orchestrate/<slug>/`, passed via `REPORT_PATH` in its prompt. The evaluator and doc-specialist read peer reports from `REVIEW_DIR=/tmp/orchestrate/<slug>/`. Two `/orchestrate` runs with different slugs share **no** filesystem state outside the git index — they can run simultaneously on the same host. The slug uniqueness invariant (Step 0.5 enforces a one-to-one slug↔worktree mapping) is the parallel-safety guarantee. If the user reuses a slug across concurrent runs, the second run will collide — refuse it and ask for a fresh slug.

---

## Workflow Types

### `feature` — Full implementation
```
0. TASK TEMPLATE  → fill + present template
   ⏸ USER REVIEW (hard gate)
   ⬇
0.5 WORKTREE      → git fetch origin
                  → git worktree add .claude/worktrees/<slug> -b feature/<slug> origin/main
                  → EnterWorktree path:.claude/worktrees/<slug>
   ⬇
1. EXPLORE        → explorer subagent(s), wiki-first
   ⬇
2. DISCUSS        → parallel perspectives → consensus
   ⬇
3. PLAN           → architect spec
   ⏸ USER REVIEW
   ⬇
4. IMPLEMENT      → developer subagent(s)
   ⬇                  ↓ problem? → DISCUSS → fix → continue
5. PARALLEL REVIEW (run simultaneously):
   ├─ DESIGN PATTERN → architecture, SOLID, anti-patterns
   ├─ CODE REVIEW    → correctness, readability
   └─ (project-specific reviewers if any)
   ⬇                  ↓ CRITICAL? → fix → re-review
6. SECURITY       → security review (if user input / auth / external APIs)
   ⬇                  ↓ MEDIUM+? → DISCUSS → remediate
7. QA             → test runner (unit + integration)
   ⬇                  ↓ tests fail? → DISCUSS → root cause → fix → re-test
8. EVALUATE       → hard gate (PASS/FAIL)
   ⬇                  ↓ FAIL? → DISCUSS → address → re-evaluate (max 3)
9. DOCUMENT       → update wiki / changelog
   ⬇
10. COMMIT        → commit + push from worktree; open PR via gh
   ⬇
11. EXIT WORKTREE → ask user: keep (resume later) | remove (PR merged)
                  → ExitWorktree action:<choice>
   ⬇
12. SESSION REPORT → run `session-cleanup` skill (canonical wrap-up format)
```

### `bugfix` — Bug fix
```
0. TASK TEMPLATE  → fill + present (with wire-first triage if applicable)
   ⏸ USER REVIEW (hard gate)
   ⬇
0.5 WORKTREE      → git fetch origin
                  → git worktree add .claude/worktrees/<slug> -b fix/<slug> origin/main
                  → EnterWorktree path:.claude/worktrees/<slug>
   ⬇
1. EXPLORE        → find the bug
   ⬇
2. DISCUSS        → root cause + fix safety → consensus
   ⬇
3. PLAN           → architect fix plan
   ⏸ USER REVIEW
   ⬇
4. IMPLEMENT
   ⬇
5. QA             → regression + targeted tests
   ⬇                  ↓ fail? → DISCUSS
6. EVALUATE       → hard gate
   ⬇
7. DOCUMENT       → bug entry / changelog
   ⬇
8. COMMIT         → commit + push from worktree; open PR via gh
   ⬇
9. EXIT WORKTREE  → ask user: keep | remove; ExitWorktree action:<choice>
   ⬇
10. SESSION REPORT → run `session-cleanup` skill
```

### `refactor` — Safe restructuring
```
0. TASK TEMPLATE  → fill + present
   ⏸ USER REVIEW (hard gate)
   ⬇
0.5 WORKTREE      → git fetch origin
                  → git worktree add .claude/worktrees/<slug> -b refactor/<slug> origin/main
                  → EnterWorktree path:.claude/worktrees/<slug>
   ⬇
1. EXPLORE        → map dependencies
   ⬇
2. DISCUSS        → approach + risk → consensus
   ⬇
3. PLAN           → backward-compat plan
   ⏸ USER REVIEW
   ⬇
4. SECURITY       → ahead of implement (refactors often regress invariants)
   ⬇                  ↓ risk? → DISCUSS
5. IMPLEMENT
   ⬇
6. QA             → behavior unchanged?
   ⬇                  ↓ behavior drift? → DISCUSS
7. EVALUATE
   ⬇
8. DOCUMENT
   ⬇
9. COMMIT         → commit + push from worktree; open PR via gh
   ⬇
10. EXIT WORKTREE → ask user: keep | remove; ExitWorktree action:<choice>
   ⬇
11. SESSION REPORT → run `session-cleanup` skill
```

### `custom` — Custom agent sequence
```
/orchestrate custom "explorer,architect,developer,security" "description"
```
User-supplied chain. Template gate optional, but the bounded evaluator loop, reviewer-report-file rule, **worktree isolation** (per Step 0.5), and final Session Report all still apply unless the user explicitly waives them.

## Penultimate step — Exit Worktree (mandatory when Step 0.5 ran)

After COMMIT (branch pushed, PR opened) and **before** the Session Report:

1. Surface the worktree path and the open PR URL.
2. Ask the user: *"Exit `.claude/worktrees/<slug>` — `keep` (resume later / address PR comments) or `remove` (PR is merging cleanly, done with this branch)?"* **In autonomous mode**, ask a fresh Opus 4.8 decision agent instead (per the [Decision-agent contract](#autonomous-mode-agent-gated-reviews)) and use its `KEEP | REMOVE` verdict.
3. Call `ExitWorktree` with the chosen `action`. Leave `discard_changes` unset (default `false`); if the tool refuses because uncommitted state lingers, surface the message and let the user decide whether to `discard_changes: true` — never pass it silently (in autonomous mode, an unexpected uncommitted-state refusal is an escalation-to-human signal, not a silent `discard_changes: true`).
4. After `ExitWorktree`, the session is back in the main checkout — the Session Report runs there, and its **Worktree Status** section records the kept-or-removed outcome plus the PR URL.

> **Do not sync `.claude/settings.local.json` back from the worktree to the main checkout** — not on `keep`, not on `remove`. The main checkout's copy is the source of truth; the worktree's copy was a per-run mirror made in Step 0.5/§"How to set up" Step 3, and may have drifted (auto-granted permissions during the run, narrower than the user's curated allow-list). Copying it back has lost manually-added entries like `Bash(*)` / `Agent(*)` in the past — see [[feedback_settings-local-no-syncback]]. If a permission auto-granted inside the worktree is worth keeping, surface it to the user and let them re-add to main manually.

If Step 0.5 was skipped (tiny change in main checkout, or `custom` workflow with worktree waived), skip this step too.

## Final step — Session Report (mandatory)

Every pipeline run ends with the `session-cleanup` skill, which emits a structured Session Report (Completed / Missed-Deferred / Learnings Saved / New Skills-Rules / Doc Updates / Worktree Status / Next Session Recommendations). See [`.claude/skills/session-cleanup/SKILL.md`](../skills/session-cleanup/SKILL.md) for the canonical template.

Trigger it inline after the Exit Worktree step (or directly after COMMIT when no worktree was used) — do not skip, even for trivial changes. The report is also produced any time the user invokes `/session-cleanup`, says "session report", "wrap up", or asks for a summary of the session.

## Agent roster

This project ships specialized subagent definitions under `.claude/agents/`. Use the named agent for each role — only fall back to the generic `general-purpose` / `Explore` / `Plan` types if a stage doesn't map cleanly to one.

| Pipeline step | Subagent (`.claude/agents/<name>.md`) | Model | Report file |
|---|---|---|---|
| 1. EXPLORE | [`wiki-explorer`](../agents/wiki-explorer.md) — wiki-first read-only research | sonnet | — |
| 2. DISCUSS | launch 2–3 of `architect` / `security-reviewer` / `wiki-explorer` in parallel as perspectives | varies | inline |
| 3. PLAN | [`architect`](../agents/architect.md) — implementation spec, no Write | opus | inline → orchestrator saves to `helpdesk-vault/plans/m<N>/<step>-<slug>.md` |
| 4. IMPLEMENT | [`developer`](../agents/developer.md) — surgical edits within plan boundary | sonnet | — |
| 5. PARALLEL REVIEW | [`design-pattern-reviewer`](../agents/design-pattern-reviewer.md) + [`code-reviewer`](../agents/code-reviewer.md) (in parallel) | sonnet | `${REVIEW_DIR}/design_pattern_review.md`, `${REVIEW_DIR}/code_review.md` (persisted in step 9) |
| 6. SECURITY | [`security-reviewer`](../agents/security-reviewer.md) | sonnet | `${REVIEW_DIR}/security_review.md` (persisted in step 9) |
| 7. QA | [`qa-analyst`](../agents/qa-analyst.md) — runs tests, classifies failures, no fixes | sonnet | `${REVIEW_DIR}/qa_report.md` (persisted in step 9) |
| 8. EVALUATE | [`evaluator`](../agents/evaluator.md) — hard PASS/FAIL gate | sonnet | `${REVIEW_DIR}/evaluation.md` (persisted in step 9) |
| 9. DOCUMENT | [`doc-specialist`](../agents/doc-specialist.md) — wiki + index + log + **persists `${REVIEW_DIR}/*.md` reports to `helpdesk-vault/plans/m<N>/<step>-reviews/`** | sonnet | — |

`REVIEW_DIR` is `/tmp/orchestrate/<slug>/` for any `feature`/`bugfix`/`refactor` run (set at Step 0.5). The slug isolates per-run state so two `/orchestrate` invocations can run concurrently on the same host.

Launching: pass the agent's name as the `subagent_type` to the Agent tool. Each agent file is its role profile; per-task context (Task Template, plan, prior reports) goes in the prompt the orchestrator sends.

**Model policy:** `architect` is the only opus agent — plan synthesis is where deep reasoning pays off. Every other agent runs on sonnet by default (cheaper, fast enough for execution and review). Override per task via the Agent tool's `model` parameter when reasoning load justifies it (e.g., upgrade `security-reviewer` or `evaluator` to opus for a particularly subtle diff).

## Wiki-first exploration

Every explorer launch starts at `helpdesk-vault/index.md`, follows `[[wiki-links]]` into concept / source / analysis / rule pages, and drops into `helpdesk-vault/raw/` or code only for gaps. This is already canonical in CLAUDE.md — the pipeline just enforces it.

Template prompt:

```
Explore <topic> for a <feature|bugfix|refactor>.

Start at helpdesk-vault/index.md. Read the most relevant wiki pages (sources, concepts,
analyses, rules) and follow [[wiki-links]] as needed. Drop into helpdesk-vault/raw/ only
when the wiki doesn't cover what's needed. Also skim
helpdesk-vault/wiki/skill-packs/index.md and identify which packs apply to this task —
flag missing-but-needed packs under "Gaps in the wiki". Report a compact
exploration summary covering: relevant pages read, key facts/constraints,
applicable + missing skill packs, gaps in the wiki.
```

## Skill packs (equipping subagents)

Feature work often needs domain-specific skills / rules / testing patterns (e.g., React conventions, Postgres migration safety, Playwright vs unit-test idioms) that don't belong in the base agent system prompts. These live as **skill packs** under `helpdesk-vault/wiki/skill-packs/` and are injected per-task by the orchestrator. Full protocol: [[wiki/rules/feature-skill-packs]].

**Prompt convention (mandatory).** When launching ANY subagent on a task with non-empty `📚 Required Skill Packs`, prepend this block to the prompt — fill `<pack-paths>` from the approved Task Template:

```
REQUIRED READING — read these wiki skill packs FIRST, before any other action:
- helpdesk-vault/wiki/skill-packs/<pack>.md
- helpdesk-vault/wiki/skill-packs/<pack>.md

Apply the rules and conventions therein throughout this task.
```

If the Required Skill Packs list is empty (e.g., wiki-only or trivial change), omit the block entirely — do not pad with unrelated packs.

**Gaps.** The explorer flags missing-but-needed packs under "Gaps in the wiki". The orchestrator decides per case:
- **Bootstrap inline** — add a "create `<pack>.md`" step to the architect's plan when scope is shallow.
- **Defer** — list under the Task Template's "Open questions" if research would be heavy.

**Maintenance.** The doc-specialist appends new rules / pitfalls discovered during a task to the relevant pack (preferred over scattering them across concept pages).

## Skill integrations (mattpocock-derived on-demand skills)

Four on-demand skills under `.claude/skills/` extend the pipeline at specific seams. They auto-load on their trigger phrases ("grill me", "diagnose this", "add a skill", "handoff"), but the orchestrator may also invoke them explicitly via the `Skill` tool at the seams below. Don't force them where they don't help — terse, scope-bound use only.

| Skill | Invoke at | Trigger conditions | Effect |
|---|---|---|---|
| **[`grill-me`](../skills/grill-me/SKILL.md)** | Step 0 — Task Template (step 5 of "How to fill the template") | Template has ≥3 `TBD` sections after recon, OR user says "grill me" / "stress-test the plan" | Sequential single-question `AskUserQuestion` prompts close ambiguity before the template is locked. Cheaper than burning architect cycles on an under-specified brief. |
| **[`diagnose`](../skills/diagnose/SKILL.md)** | Reactive DISCUSS — invoked when QA FAIL, evaluator FAIL on a non-obvious issue, developer hits an unexpected error, OR a wiki/code contradiction surfaces | Bug / regression / contradiction without a fast reproduction signal | Phase-1 feedback loop construction (failing test / curl mavera / replay) **before** hypothesizing; 3–5 ranked falsifiable hypotheses; targeted instrumentation; regression test at the correct seam. Returns root cause + fix recommendation to the orchestrator for routing to developer. |
| **[`write-a-skill`](../skills/write-a-skill/SKILL.md)** | Inside the architect's plan (as a bootstrap step) when the explorer flagged "Missing-but-needed packs", OR step 9 DOCUMENT when a recurring workflow surfaces | New pack genuinely needed and not a trivial extension of an existing one | Authors `helpdesk-vault/wiki/skill-packs/<slug>.md` with required frontmatter (`name` + `description: "<capability>. Use when <context>."` ≤1024 chars, third-person) per [[wiki/rules/feature-skill-packs]]; registers in `skill-packs/index.md`; appends to `helpdesk-vault/log.md`. |
| **[`handoff`](../skills/handoff/SKILL.md)** | Anytime — typically before context compaction or when the user pauses mid-flight (e.g., after PLAN approval but before IMPLEMENT) | Conversation approaching the compaction window, OR session resuming in a new context window | Writes `/tmp/handoff-<id>.md` referencing existing artifacts (Task Template, architect plan at `helpdesk-vault/plans/<milestone>/<step>.md`, reviewer reports at `helpdesk-vault/plans/<milestone>/<step>-reviews/`) — does NOT duplicate content, links to it. Use instead of `session-cleanup` when the work is mid-flight rather than wrapping up. |

`session-cleanup` (local, not mattpocock) remains the final pipeline step.

## Plan storage

Plans and reviewer outputs are durable — they live in the repo, not `/tmp/`.

- **Ultraplan / milestone roadmap** — `~/.claude/plans/<auto-named>.md` is the landing zone for Ultraplan-pasted content per [[user_ultraplan-workflow]]. Mirror to `helpdesk-vault/plans/m<N>/ultraplan.md` (with a Progress checklist at the top) before launching the milestone's first `/orchestrate` run. The repo copy is the source of truth for status; both files are updated on plan revisions.
- **Per-sub-step architect plan** — the architect produces an inline plan; the orchestrator saves it as `helpdesk-vault/plans/m<N>/m<N>.<n>-<slug>.md` (replacing the old `/tmp/m<N>.<n>_plan.md` convention). Lead with a Completion checklist linking to reviewer reports.
- **Reviewer / QA / evaluator outputs** — subagents write at runtime to the path the orchestrator passes as `REPORT_PATH` in their prompt. For `/orchestrate` runs that path is `/tmp/orchestrate/<slug>/<role>.md` (see Step 0.5 and the "Reviewer report files" table). The doc-specialist (step 9) **copies** the whole directory to `helpdesk-vault/plans/m<N>/m<N>.<n>-reviews/<role>.md` before COMMIT, so each milestone's audit trail lives in the repo.

Convention details: see [[plans/README|helpdesk-vault/plans/README.md]].

## Pipeline rules

1. **Always start at the wiki** — `helpdesk-vault/index.md` is the entry point.
2. **Step 0 task template is a hard gate** — no subagent runs until the filled template is approved (by the user, or by the Opus 4.8 decision agent in [autonomous mode](#autonomous-mode-agent-gated-reviews)).
3. **Worktree isolation is the default** — every `feature` / `bugfix` / `refactor` runs inside `.claude/worktrees/<slug>` per Step 0.5; the main checkout stays free for parallel review. Skip only for tiny changes (with the user's acknowledgement) or when explicitly waived for `custom`.
4. **Always run DISCUSS** for non-trivial work — skip only for trivial changes.
5. **Always pause after architect plan** for approval — the user, or the Opus 4.8 decision agent in [autonomous mode](#autonomous-mode-agent-gated-reviews).
6. Launch **parallel agents** whenever the work is independent (explore, discuss, parallel review).
7. **Reviewers write reports to files** — see the next section.
8. **Bounded evaluator loop** — max 3 evaluate→fix cycles before escalating to a human.
9. **Security gate** is mandatory whenever a change touches: user input, auth, external APIs, or data with isolation requirements.
10. The doc-specialist step updates the wiki: a durable analysis should be filed under `helpdesk-vault/wiki/analyses/`, the index updated, and `helpdesk-vault/log.md` appended. It **also marks status**: tick the per-step plan's `## Completion checklist` (and set `status: shipped` if the plan has that frontmatter), tick the milestone roadmap/ultraplan Progress row if one exists, and close/open the matching live tracker (`helpdesk-vault/TODO.md` / `helpdesk-vault/BUGS.md`). Saving the plan file alone is not enough — see `doc-specialist.md` *What to update* #7.

## Reviewer report files (truncation workaround + parallel-safety)

Subagent return summaries are frequently truncated mid-thought when the agent runs in the background or produces long output. Tell every reviewer / qa / evaluator subagent to **write its final report to a fixed path**, then the orchestrator reads that file deterministically. The path is also slug-namespaced so concurrent `/orchestrate` runs do not overwrite each other.

Let `REVIEW_DIR=/tmp/orchestrate/<slug>/` (created at Step 0.5). The per-role paths are:

| Role | `REPORT_PATH` (passed to subagent) |
|------|------------------------------------|
| design-pattern review | `${REVIEW_DIR}/design_pattern_review.md` |
| code review | `${REVIEW_DIR}/code_review.md` |
| security review | `${REVIEW_DIR}/security_review.md` |
| qa | `${REVIEW_DIR}/qa_report.md` |
| evaluator | `${REVIEW_DIR}/evaluation.md` |

The evaluator and doc-specialist additionally receive `REVIEW_DIR` so they can read peer reports and persist the whole directory to `helpdesk-vault/plans/m<N>/m<N>.<n>-reviews/` respectively.

Required addition to every such prompt (write-stub-FIRST is the part that actually fixes the truncation — naive "write at end" prompts still truncate):

```
REPORT_PATH: /tmp/orchestrate/<slug>/<role>.md
REVIEW_DIR:  /tmp/orchestrate/<slug>/        # evaluator + doc-specialist only

WRITE a stub file to REPORT_PATH IMMEDIATELY (Status: in_progress) BEFORE
any Read/Bash/Glob. Then Edit it iteratively as you investigate. The
Final Write call MUST contain the COMPLETE report — do NOT exit until
that is done.

Format: markdown, under 350 words. Sections: Status (PASS/FAIL), Findings
(severity + file:line), Passing bullets. Final reply: ≤1 sentence +
REPORT_PATH.
```

After launching, the orchestrator reads the file with the Read tool rather than relying on the subagent's return message.

**Re-launch template** when a subagent leaves the file as a stub anyway:

```
REPORT_PATH: /tmp/orchestrate/<slug>/<role>.md

CRITICAL: Your previous run left REPORT_PATH as a stub. The Final Write
tool call MUST contain the COMPLETE report. Do NOT exit until the full
report is written. Final reply ≤1 sentence + REPORT_PATH.

1. Write a stub immediately.
2. Investigate.
3. Write the FINAL report (overwrite the stub) before your final reply.
```

If a third re-run still stubs out, **reconstruct the report from the truncated `result` field plus session context** and Write it directly.

## Collaboration — meeting room

Subagents are a team that discusses, reports, and debates, not workers in isolation.

**Proactive DISCUSS** runs before PLAN to build consensus from multiple perspectives launched in parallel.

**Reactive DISCUSS** can be invoked from any step when something goes wrong:
- QA fails → discuss root cause before patching (consider invoking [`diagnose`](../skills/diagnose/SKILL.md) for non-obvious failures — build a Phase-1 feedback loop before hypothesizing)
- Security finds MEDIUM+ → discuss remediation options
- Evaluator rejects → discuss what was missed (consider [`diagnose`](../skills/diagnose/SKILL.md) if the rejection points at a subtle behavioral bug rather than missing scope)
- Developer hits ambiguity → discuss clarification
- Wiki page contradicts the code → invoke [`diagnose`](../skills/diagnose/SKILL.md) (Phase-1 step 11 — preserve the disagreement per CLAUDE.md §4)

Rules:
1. Launch perspectives **in parallel** (never sequential).
2. Reports flow forward — each subagent's output feeds the next.
3. Conflicts resolved explicitly: **security > convenience, simplicity > elegance.**
4. Every meeting ends with a **clear decision** — not "let's see".
5. Keep meetings focused — one topic, short reports.

## Change classification

Before starting, classify:
- **New feature** → `feature` workflow
- **Update existing feature** → `feature` workflow (mention old-flow handling in the template)
- **Bug** → `bugfix` workflow (apply wire-first triage if symptom is downstream)
- **Restructuring with no behavior change** → `refactor` workflow

---

## What was deliberately dropped from the Astery original

For traceability when comparing to [[wiki/sources/orchestrate-skill]]:

- **Stack-specific dev-environment lifecycle** (Docker compose, `:8080/health`, `:3000`, stale-binary check, Next.js port fallback). This project has no service stack.
- **Browser verification step + UI/UX reviewers + Playwright E2E tiers.** No browser surface in this repo.
- **`go-developer` / `frontend-developer` / `build-fixer` / `chrome MCP` references.** Replaced with generic developer role.
- **RTK output-recovery section.** Tool-environment-specific; not assumed here.
- **Multi-tenant isolation framing** in security review. Generalized to "isolation requirements".
- **Auto-commit threshold + push discipline.** Left to operator judgment.
- **Internal incident citations** (BUG-053, MH-107, `[[pipeline/browser-verification]]`, `[[concepts/ui-browser-verification]]`). Not present in this wiki — the truncation-workaround rationale is kept inline above.
