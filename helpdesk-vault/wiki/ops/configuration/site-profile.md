---
type: ops
tags: [ops, configuration, environment]
updated: 2026-07-16
status: current
sources: [".env.example", "src/copilot/config.py"]
---

# Site Profile Config

Operator-authored framing that tailors the classify + answer prompts to the
embedding site (single-tenant: one process per site). Path wins over inline;
unconfigured → today's default prompts, byte-for-byte. A configured-but-broken
profile **fails startup**. See [[wiki/concepts/site-profile]].

| Variable | Default | Purpose |
|----------|---------|---------|
| `COPILOT_SITE_PROFILE_PATH` | *(empty)* | Path to a JSON site profile (`version: 1`; framing text only — name, description, domain, tone, topic_scope, example_questions, out_of_scope_handling). Sample: `examples/site_profile.example.json`. |
| `COPILOT_SITE_PROFILE` | *(empty)* | Inline JSON profile; used only when `_PATH` is unset. |

Part of [[wiki/ops/configuration]].
