---
type: security
tags: [sensitivity, authorization, server-authoritative, verification, fail-closed]
updated: 2026-07-09
status: current
sources: ["src/copilot/sensitivity.py", "src/copilot/guardrails.py", "src/copilot/config.py", "src/copilot/actions.py"]
---

# Sensitivity Model

**TL;DR:** Every registered action carries a fixed, server-authoritative sensitivity level: **L1**
(autonomous), **L2** (confirm), or **L3** (critical, second factor). The level is an `IntEnum`
property of the `Action` in the registry — the LLM can never set, raise, or downgrade it. Outside
dev mode, L3 hard-refuses unless a real verifier is wired in, and `validate_config` fails fast on
unsafe production settings.

## The three tiers

`SensitivityLevel` is an `IntEnum` (`src/copilot/sensitivity.py:10`):

| Level | Name | Meaning | Guard route |
|---|---|---|---|
| 1 | `L1_AUTONOMOUS` | Safe, reversible reads/low-risk actions; run immediately. | `execute` |
| 2 | `L2_CONFIRM` | Mutating but recoverable; require an explicit user confirm. | `needs_confirmation` |
| 3 | `L3_CRITICAL` | Irreversible / high-impact; require a second factor. | `needs_verification` |

The level is attached to each action at registration time — e.g. `search_products` and
`get_faq_answer` are L1, `update_profile` is L2, and `checkout` and `delete_account` are L3. See
[[wiki/concepts/actions-and-adapters]] for the full catalog.

## Server-authoritative principle

The single most important property of this model: **the LLM output never sets or changes the
level.** The level is a static property of the registered `Action` and is always read from the
registry, never from anything the model produced.

- `SensitivityLevel` being an `IntEnum` means "more sensitive" is literally "numerically greater",
  which makes downgrade detection a simple comparison.
- The classify prompt (`src/copilot/nodes/classify.py`) explicitly forbids the model from emitting
  any `sensitivity` or `risk` field at all — see [[wiki/security/guardrails]] for the full prompt
  invariant set.
- `plan_node` and `run_confirm` both look the level up from the registry (`get_action(...)`),
  never from stored or model-supplied integers.

### The `parse_level` / `is_downgrade` future seam

Two helpers exist for a **future** dynamic-catalog feature (runtime per-site action registration,
FUTURE.md round 5) and are **not** on the live enforcement path today:

- `parse_level(value)` (`src/copilot/sensitivity.py:27`) parses either an enum name
  (`"L1_AUTONOMOUS"`) or an integer string (`"1"`) into a `SensitivityLevel`, raising `ValueError`
  on anything unknown.
- `is_downgrade(requested, registered)` (`src/copilot/sensitivity.py:42`) returns `True` when
  `requested < registered` — i.e. when a caller is trying to assign a **less** restrictive level
  than the registry requires. Live code reads the registry directly; this helper is the seam where
  a dynamically registered action's requested level would be validated against a trusted baseline.

## From level to route — `guardrails.evaluate`

`guardrails.evaluate(action)` (`src/copilot/guardrails.py:51`) maps the action's registry level to
a `GuardDecision`: L1 → `execute`; L2 → `needs_confirmation` with a generic prompt; L3 →
`needs_verification` with `verification_required=True` (the human-readable consequences are filled
in later, in `respond`, from the plan). Full behavior: [[wiki/security/guardrails]].

## Enforcing the second factor — `enforce_verification`

`enforce_verification(level, code, verifier)` (`src/copilot/guardrails.py:77`) is a **no-op for L1
and L2**. For **L3** it raises `VerificationError` when the code is missing or the verifier rejects
it. This is called in `run_confirm` **before** the plan is claimed, so a failed verification does
not consume the single-use plan and the user can retry ([[wiki/security/guardrails]]).

### `DevStubVerifier` and the production hard-refuse

`DevStubVerifier(dev_code)` (`src/copilot/guardrails.py:38`) is explicitly **dev-only** ("Never use
in production"): it accepts a code iff it is non-empty and equals the configured `DEV_VERIFY_CODE`.

Critically, `run_confirm` does **not** fall back to the stub in production. When an L3 action is
confirmed and `dev_mode` is false, it returns `blocked` with refusal code
`verification_unavailable` — it refuses to execute a critical action rather than trust a dev stub.
Only inside `dev_mode` does it construct a `DevStubVerifier` and call `enforce_verification`, and
even then a failed verify yields `blocked` / `verification_failed` **without** claiming the plan.

## Fail-fast configuration — `validate_config`

`validate_config` (`src/copilot/config.py:87`) refuses to start on unsafe production settings. When
**not** in dev mode it raises `RuntimeError` if either:

- the second-factor code is still the default `"000000"` or is shorter than 6 characters, or
- `CRAWL_ALLOW_PRIVATE` is true (which would let the crawler reach private/internal addresses —
  see [[wiki/security/ssrf-defense]]).

This runs in the app lifespan ([[wiki/architecture/http-api]]) so a misconfigured production
instance never comes up. The config module's guidance is blunt: "Never log the API key or
service_token."

## See also

- [[wiki/security/guardrails]] — the full invariant set, verify-before-claim, prompt containment
- [[wiki/concepts/actions-and-adapters]] — where each action's level is declared
- [[wiki/architecture/agent-graph]] — guard routing and the separate `run_confirm` entry
- [[wiki/architecture/http-api]] — `validate_config` fail-fast in the lifespan
- [[wiki/ops/configuration]] — `DEV_VERIFY_CODE`, `COPILOT_DEV_MODE`, and related knobs
- [[wiki/security/ssrf-defense]] — why `CRAWL_ALLOW_PRIVATE` is a production hard-fail
- [[overview]]
