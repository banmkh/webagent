---
type: concept
tags: [actions, manifest, schema]
updated: 2026-08-27
status: current
sources: ["src/copilot/action_manifest.py", "src/copilot/sensitivity.py"]
---

# Manifest schema (version 1)

`action_manifest.py` parses a manifest into the same `Action` objects the demo catalog uses, so the classifier prompt, `build_plan` / `guard` / `execute` pipeline, and confirm flow all work unchanged.

```json
{
  "version": 1,
  "actions": [{
    "name": "topup_wallet",
    "description": "Add funds to the user's wallet. Required: amount.",
    "sensitivity": "L2",                 // L1 | L2 | L3 (or full enum names)
    "method": "POST",
    "path": "/api/wallet/topup",          // may contain {arg} placeholders
    "args": [{"name": "amount", "required": true, "description": "..."}],
    "body": {"amount": "{amount}"},       // template; {arg} and {ctx.user_ref}
    "consequences": ["Add {amount} to your wallet balance"]
  }]
}
```

- **`parse_manifest(data)`** validates and builds the `Action` list; **`load_manifest_actions()`** reads the env-configured manifest. A configured-but-broken manifest **raises `ManifestError` (fail fast)**, never silently falling back to demo actions.
- **Sensitivity** accepts short forms `L1`/`L2`/`L3` (via `sensitivity.parse_level`) as well as full enum names — a static, server-owned [[wiki/security/sensitivity-model|level]] per action, never set by the LLM.

↩ Hub: [[wiki/concepts/host-actions]]

## `args[].enum` (2026-08-27)

Optional closed set of allowed string values for an argument (`"enum": ["short", "medium", "long"]`),
carried from the host's JSON schema (`enum` / pydantic `Literal`) by `scripts/build_steamclone_manifest.py`.
Three effects: the classify catalog line renders it (`length (optional, one of short|medium|long)`) so the
model copies a value instead of inventing one; the manifest build refuses any other value
(`ActionError: … must be one of …` → `needs_clarification` naming the set) before the host sees it; and
`editable_args` on confirm cards carries `enum` for the edit form. Motivation: the load test caught the model
sending `length: "one-line"` (host 422) because the catalog only listed arg names. Must be a non-empty list
of strings (`ManifestError` otherwise). Tests: `tests/test_action_manifest.py::test_enum_*`.

