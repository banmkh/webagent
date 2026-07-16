---
type: concept
tags: [actions, manifest, templating, idor]
updated: 2026-07-16
status: current
sources: ["src/copilot/action_manifest.py"]
---

# Template substitution

`build(args, ctx)` fills the declared `path` and `body` templates:

- **`{arg}`** → the validated user argument; **`{ctx.user_ref}` / `{ctx.session_ref}`** → the server-authoritative identifier from `ActionBuildCtx`. `{ctx.*}` resolves **only** to ctx fields, never to args — so a template can inject the authenticated `user_ref`, but an *argument* named `user_ref` can never override it.
- **Path** substitutions are percent-encoded (safe for path segments / query values).
- **Body**: a field whose value is a single `{arg}` placeholder **preserves the arg's type** (a number stays a number); an optional field whose arg was not supplied is **dropped entirely** (no empty values sent).

↩ Hub: [[wiki/concepts/host-actions]]
