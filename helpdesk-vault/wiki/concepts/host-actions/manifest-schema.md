---
type: concept
tags: [actions, manifest, schema]
updated: 2026-07-16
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
