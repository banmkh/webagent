---
type: security
tags: [verification, l3, second-factor, retryable]
updated: 2026-07-16
status: current
sources: ["src/copilot/guardrails.py"]
---

# Enforcing the second factor — enforce_verification

`enforce_verification(level, code, verifier)` (`src/copilot/guardrails.py:77`) is a **no-op for L1 and L2**. For **L3** it raises `VerificationError` when the code is missing or the verifier rejects it. This is called in `run_confirm` **before** the plan is claimed, so a failed verification does not consume the single-use plan and the user can retry ([[wiki/security/guardrails]]).

Dev stub + production hard-refuse: [[wiki/security/sensitivity-model/dev-stub-verifier]].

Hub: [[wiki/security/sensitivity-model]]
