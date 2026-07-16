---
type: concept
tags: [actions, token-forwarding, security, ephemeral-state]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/execute.py", "src/copilot/graph.py"]
---

# Forwarded token — safety properties

The forwarded host-session token is handled so it never becomes a durable liability:

- Forwarded **only for a VERIFIED caller**.
- **Never logged or persisted**: it is kept out of `host_context` and threaded through the ephemeral `auth_bearer` state key into `execute_node` (L1) and `run_confirm` (L2/L3). The graph has no checkpointer, so state never survives the request.
- The co-pilot introduces **no trust anchor of its own** — it can only do what the user's own token already permits, and the host API applies its own authorization (`require_role`, etc.).

↩ Hub: [[wiki/concepts/host-actions]] · how it is forwarded: [[wiki/concepts/host-actions/token-forwarding]]
