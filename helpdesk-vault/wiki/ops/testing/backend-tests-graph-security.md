---
type: ops
tags: [ops, testing, pytest]
updated: 2026-07-16
status: current
sources: ["tests/test_graph.py", "tests/test_ssrf.py"]
---

# Backend Tests — Graph & Security

| File | Coverage |
|------|----------|
| `test_graph.py` | Router functions `_after_classify` / `_after_generate` / `_after_guard` / `_after_manager` / `_after_retrieve`, plus mocked end-to-end runs. |
| `test_guardrails.py` | The sensitivity→route map (L1 execute / L2 confirm / L3 verify), `DevStubVerifier`, and `enforce_verification`. |
| `test_sensitivity.py` | Sensitivity enum ordering, `parse_level`, and `is_downgrade`. |
| `test_ssrf.py` | IP classification: loopback / private / link-local / multicast / IPv6 / unparseable all blocked, public allowed; resolve-and-reject; no real network. |
| `test_node_observability.py` | Silent exception fallbacks must log the exception **type only, never the message** — a swallowed 402 once hid for hours, and messages can leak prompt/key fragments. |
| `test_llm_retry.py` | *(new / uncommitted)* Retry of transient 429 / 5xx / malformed responses; **402 is NOT retried**. |

Cross-refs: [[wiki/security/sensitivity-model]], [[wiki/security/guardrails]], [[wiki/security/ssrf-defense]], [[wiki/architecture/agent-graph]], [[wiki/llm/failure-modes]].

Part of [[wiki/ops/testing]].
