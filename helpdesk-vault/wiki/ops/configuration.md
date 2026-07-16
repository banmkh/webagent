---
type: ops
tags: [ops, configuration, environment, secrets]
updated: 2026-07-15
status: current
sources: [".env.example", "docker-compose.yml", "src/copilot/config.py"]
---

# Configuration

**TL;DR:** The co-pilot is configured entirely through ~30 environment variables, grouped by concern (LLM, auth/security, knowledge/RAG, eval critic, crawl, database). Almost every variable has a safe default; the ones that matter most in production are `COPILOT_SERVICE_TOKEN`, `COPILOT_DEV_MODE=false`, and `DATABASE_URL`. `.env` is gitignored and carries live secrets — never commit it.

## How config is loaded

Variables are read from the process environment (in local dev, from `.env`, copied from `.env.example`). Under Docker Compose, `DATABASE_URL` is hardcoded and the rest pass through with the defaults below. See [[wiki/ops/docker-and-ci]].

**Secrets discipline:** `.env` holds live secrets (the OpenRouter key, the service token) and is gitignored. Never commit it, never paste key values into the wiki, PRs, or logs. The live `.env` additionally sets `COPILOT_MAX_TOKENS` and `CRAWL_ALLOW_PRIVATE` beyond the example.

## LLM

| Variable | Default | Purpose |
|----------|---------|---------|
| `OPENROUTER_API_KEY` | *(empty)* | API key for the LLM provider (OpenRouter). |
| `COPILOT_MODEL` | `openai/gpt-4o-mini` | RAG answerer, and the fallback model for any other role left unset. |
| `CLASSIFY_MODEL` | *(empty → `COPILOT_MODEL`)* | Model for the classify node. |
| `EVAL_MODEL` | *(empty → `COPILOT_MODEL`)* | Model for the critic; a *different family* is recommended to decorrelate errors from the answerer. |
| `COPILOT_LLM_BASE_URL` | *(empty → OpenRouter)* | OpenAI-compatible backend override. Local dev can point at `scripts/claude_llm_shim.py` (`http://host.docker.internal:8096/v1`) — headless Claude on the owner's own subscription, **dev only, never for serving other users**. |
| `COPILOT_MAX_TOKENS` | `768` | Per-request output token cap (keeps within free-tier ceilings). |
| `COPILOT_CLASSIFY_MAX_TOKENS` | `64` | Output cap for the classify call *only*, separate from the answer budget, so routing survives a lower affordability ceiling than a full answer. Small (classify emits a short JSON verdict) but sized to fit `action_args` without truncating — see [[wiki/llm/failure-modes]]. |

Model routing rationale is in [[wiki/llm/provider-and-models]]; the critic in [[wiki/concepts/abstain-and-critic]].

## Site profile

Operator-authored framing that tailors the classify + answer prompts to the embedding site
(single-tenant: one process per site). Path wins over inline; unconfigured → today's default
prompts, byte-for-byte. A configured-but-broken profile **fails startup**. See [[wiki/concepts/site-profile]].

| Variable | Default | Purpose |
|----------|---------|---------|
| `COPILOT_SITE_PROFILE_PATH` | *(empty)* | Path to a JSON site profile (`version: 1`; framing text only — name, description, domain, tone, topic_scope, example_questions, out_of_scope_handling). Sample: `examples/site_profile.example.json`. |
| `COPILOT_SITE_PROFILE` | *(empty)* | Inline JSON profile; used only when `_PATH` is unset. |

## Auth & security

| Variable | Default | Purpose |
|----------|---------|---------|
| `COPILOT_SERVICE_TOKEN` | *(empty)* | Shared-secret bearer for `/v1/chat` and `/v1/confirm`. **Always required for `/v1/admin/*`, even in dev.** If unset: non-admin routes pass through, and startup emits a WARNING. |
| `COPILOT_DEV_MODE` | `true` | `false` = production enforcement: requires a *strong* `DEV_VERIFY_CODE` (≥6 chars, not `000000`) and rejects the stub 2FA verifier. |
| `DEV_VERIFY_CODE` | `000000` | Dev-mode L3 second factor. |
| `PLAN_TTL_SECONDS` | `900` | Validity window for a pending plan. |
| `COPILOT_CORS_ORIGINS` | *(empty)* | Comma-separated allowed origins; empty = no CORS headers emitted. |
| `HOST_API_BASE_URL` | `http://localhost:8000` (compose: `http://host.docker.internal:8000`) | Base URL of the host application's API, used by the execute adapter. |

Auth enforcement and the sensitivity tiers are in [[wiki/security/sensitivity-model]] and [[wiki/security/guardrails]]; the execute adapter in [[wiki/concepts/actions-and-adapters]].

## Knowledge & RAG

| Variable | Default | Purpose |
|----------|---------|---------|
| `KNOWLEDGE_DIR` | `helpdesk-vault/knowledge` | Static corpus directory, scanned at startup (`*.md` / `*.txt`). |
| `KB_TOP_K` | `4` | Number of chunks retrieved per query. |
| `KB_MIN_SCORE` | `0.3` | Minimum retrieval score; below this the agent abstains rather than answer. |
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | fastembed ONNX model, baked into the image at build time. |
| `DATABASE_URL` | *(empty; compose sets it)* | When set → Postgres plan store + pgvector retrieval. Unset → in-memory store and retrieval. |

RAG flow: [[wiki/knowledge/rag-pipeline]]; persistence: [[wiki/knowledge/database]]; the abstain threshold: [[wiki/concepts/abstain-and-critic]].

## Eval critic

| Variable | Default | Purpose |
|----------|---------|---------|
| `EVAL_ENABLED` | `true` | Master switch for the critic. |
| `EVAL_MIN` | `3` | Minimum score (1–5) required for **both** groundedness and relevance. |
| `EVAL_MAX_ATTEMPTS` | `1` | Regenerate attempts before abstaining, clamped to `[0,3]`. |
| `EVAL_STRONG_SCORE` | `0.75` | Retrieval score at or above which the critic is skipped (the retrieval is strong enough to trust). |

Full critic loop: [[wiki/concepts/abstain-and-critic]].

## Crawl

| Variable | Default | Purpose |
|----------|---------|---------|
| `CRAWL_MAX_PAGES` | `50` | Page budget per crawl. |
| `CRAWL_TIMEOUT` | `10.0` | Per-request timeout (seconds). |
| `CRAWL_USER_AGENT` | `copilot-crawler/0.1` | UA string, matched against `robots.txt`. |
| `CRAWL_KNOWLEDGE_GATE` | `true` | Enable the knowledge-centroid relevance gate. |
| `CRAWL_KNOWLEDGE_MARGIN` | `0.05` | Gate margin; larger keeps more pages. |
| `CRAWL_ALLOW_PRIVATE` | *(empty)* | **DEV ONLY** — relaxes SSRF defense to allow localhost/private addresses. Blocked when `COPILOT_DEV_MODE=false`. |

Crawler internals and gates: [[wiki/knowledge/crawler]]; SSRF defense: [[wiki/security/ssrf-defense]].

## User authentication (CDP-style JWT gate)

| Env | Default | Purpose |
|-----|---------|---------|
| `COPILOT_AUTH_PUBLIC_KEY` | (empty) | Host's PEM public key that verifies user JWT signatures. **Empty → gate disabled (open); set → gate enforced.** `\n` escapes are unwrapped. |
| `COPILOT_AUTH_PUBLIC_KEY_PATH` | (empty) | Path to the PEM public key (wins over the inline var). |
| `COPILOT_AUTH_ISSUER` | (empty) | Expected `iss` claim; verified only when set. |
| `COPILOT_AUTH_AUDIENCE` | (empty) | Expected `aud` claim; verified only when set. |
| `COPILOT_AUTH_ALGORITHMS` | `EdDSA,ES256` | Accepted JWT signature algorithms (comma-separated). |

When a public key is configured, actions require an authenticated caller and guests are limited to
the docs/question path — see [[wiki/security/guardrails]] (user authentication).

## See also

- [[wiki/ops/docker-and-ci]] — how these vars are wired in compose and the image
- [[wiki/security/sensitivity-model]] — `COPILOT_SERVICE_TOKEN`, `COPILOT_DEV_MODE`, verify codes
- [[wiki/security/ssrf-defense]] — `CRAWL_ALLOW_PRIVATE`
- [[wiki/knowledge/rag-pipeline]] — `KB_*`, `EMBED_MODEL`
- [[wiki/knowledge/database]] — `DATABASE_URL`
- [[wiki/concepts/abstain-and-critic]] — `EVAL_*`
- [[wiki/llm/provider-and-models]] — model routing vars
- [[overview]]
