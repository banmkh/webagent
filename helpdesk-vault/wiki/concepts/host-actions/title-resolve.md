---
type: concept
tags: [actions, resolve, title, idor]
updated: 2026-07-16
status: current
sources: ["src/copilot/action_manifest.py", "src/copilot/nodes/execute.py"]
---

# Resolving a title to an id (the `resolve` block)

Users say *"buy War Thunder"*, not *"buy game `a1b2…`"*. So an action may declare a **`resolve`** block: a read lookup that turns a user-supplied value into a resource id **before** the state-changing call, so **the LLM never has to supply an id** — the advertised arg is just `title`.

```json
"resolve": {
  "from": "title",                       // the user arg to resolve
  "into": "game_id",                     // the path/body key it fills
  "method": "GET",
  "path": "/api/games/?search={title}",  // read lookup on the host API
  "list_key": "items",                   // array key in the response
  "match_field": "title",                // exact (case-insensitive) match wins
  "id_field": "id"                       // field to lift as the id
}
```

`resolve_action_args` (in `action_manifest.py`) runs in the execute path — `execute_node` (L1) and `run_confirm` (L2/L3) — **before** `build`, using the **same forwarded user token**, so the lookup only sees what the user may see. Match rules (tuned for safety on an L3 purchase): an **exact** case-insensitive match on `match_field` wins; else a **single** result is used; else (zero, or several with no exact match) it **raises** → the turn refuses (`resolve_failed`) rather than guess a wrong id.

↩ Hub: [[wiki/concepts/host-actions]] · vs. opt-in ids + gap: [[wiki/concepts/host-actions/resolve-vs-resource]]
