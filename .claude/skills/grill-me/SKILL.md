---
name: grill-me
description: Interview the user with sequential single-question prompts to align on a plan or design before coding. Recommends a default answer for each question and walks the decision tree until both sides share the same mental model. Use when the user asks to "grill me", "stress-test the plan", "interview me on this", or hands over an ambiguous brief that needs scope-locking but doesn't warrant a full /orchestrate run.
---

# grill-me

Pre-implementation alignment via sequential questioning. Sits **below** the `/orchestrate` Task Template gate — use for small / medium asks where a full pipeline is overkill but blind implementation would burn cycles.

## When to invoke

- The user hands over a brief with gaps, ambiguity, or undocumented assumptions.
- The user explicitly asks to be "grilled", "stress-tested", or "interviewed".
- You're about to write code that hinges on a decision the user hasn't made yet.

Escalate to `/orchestrate` instead if the scope is large enough to need parallel reviewers, multi-file edits, or formal acceptance criteria.

## Procedure

### 1. Ground yourself first

Before asking anything, do **light recon**: read `helpdesk-vault/index.md` and the 1–2 wiki pages most relevant to the brief. If the answer to a candidate question is **already in the wiki**, don't ask it — answer it yourself and cite the page.

### 2. Ask one question at a time

- Use `AskUserQuestion` with a clear, specific prompt — no compound questions.
- **Always include a recommended default answer** ("(Recommended)" on the strongest option, listed first).
- Provide 2–4 mutually exclusive options. The user can always type "Other".
- Order: foundational decisions first, downstream consequences after.

### 3. Walk the decision tree

After each answer:
- Note the decision in a running summary.
- Identify what the answer makes possible / impossible.
- Ask the next question the previous answer opened up.

Stop when:
- All decisions needed to write a focused 3–5 bullet plan are made, OR
- The user signals "enough, go" / "that's enough grilling".

### 4. Surface the plan

Once aligned, output a short summary:

```
## Plan
- <bullet>
- <bullet>
- <bullet>

## Decisions locked
- <Q> → <A>
- <Q> → <A>

## Out of scope
- <bullet> — why
```

Then proceed with implementation, or hand off to `/orchestrate` if grilling revealed scope larger than expected.

## Anti-patterns

- **Don't batch-ask.** Five questions in one prompt = the user picks defaults on all without thinking. One at a time.
- **Don't ask questions the wiki already answers.** Grounding > interrogation.
- **Don't ask "is this approach OK?"** at every step — that's checking, not aligning. Ask about actual trade-offs.
- **Don't grill forever.** When the answer is "I don't know, you decide", that's a decision too. Move on.

## Related
- `.claude/commands/orchestrate.md` — when the brief grows beyond grill-scale, escalate here.
- [[wiki/concepts/multi-agent-orchestration-pipeline|Multi-Agent Orchestration Pipeline]] — the broader pipeline this skill complements.

## Adapted from
[mattpocock/skills `/grill-me`](https://github.com/mattpocock/skills/tree/main/skills/productivity/grill-me) — tightened to fit our `AskUserQuestion` mechanic and wiki-first grounding.
