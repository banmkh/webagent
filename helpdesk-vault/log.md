# Wiki Log

Append-only record of ingests / updates / queries / lints. Newest last.

## [2026-07-09] ingest | Initial wiki build — full codebase synthesis → new: all 21 wiki pages, [[overview]], [[index]]
Built from four parallel code-exploration passes (core, knowledge+crawl, widget+contract, ops+tests+history) at commit d724a19 (+ uncommitted round-5 llm.py retry work, documented as such). Schema: CLAUDE.md §9 + [[wiki/rules/wiki-maintenance]].

## [2026-07-09] lint | initial link check: 340 links, 1 fixed
Vault relocated mid-session from `docs/` to `helpdesk-vault/` (now the Obsidian root); [[index]], [[overview]], [[log]] written at the new root. Fixed `[[../index]]` → `[[index]]` in [[wiki/rules/wiki-maintenance]]. (`[[a]]`/`[[b]]` in that page are placeholder examples in a code snippet, not links.)

## [2026-07-09] update | Vault move docs/ → helpdesk-vault/ propagated to code + schema → touched: [[wiki/rules/wiki-maintenance]], [[wiki/ops/docker-and-ci]], [[wiki/ops/configuration]], [[wiki/knowledge/rag-pipeline]], [[wiki/widget/streaming-client]], [[wiki/history/slices]]
User relocated the vault; synced the hard path dependencies: `Dockerfile` COPY, `config.py` KNOWLEDGE_DIR default, `.env.example`, CLAUDE.md §9, `.claude/` agent glue, and all stale `docs/` references in wiki pages. Recorded the vault↔runtime coupling (knowledge/ is the seed KB corpus) as a ⚠️ in [[wiki/rules/wiki-maintenance]].

## [2026-07-09] update | Auth-gated features + CDP docs KB → touched: [[wiki/security/guardrails]], [[wiki/ops/configuration]], [[wiki/architecture/http-api]]
Requirement: guests chat about API docs only; action features require login (CDP-style auth). (1) Crawled docs.cdp.coinbase.com into the KB (229 docs / 1346 chunks) so guests can ask about the CDP API. (2) Auth gate on branch feature/auth-gated-features: new src/copilot/auth.py verifies a short-lived host-signed JWT (EdDSA/ES256, exp/nbf/iss/aud) against COPILOT_AUTH_PUBLIC_KEY; identity/roles only from verified claims (host_context.user_ref overridden); plan_node refuses guest actions (authentication_required), /v1/confirm 401s guests; opt-in (enforced only when a key is set); widget forwards a fresh token per request via getAuthToken. 16 tests, pyjwt[crypto] added, docker+vitest green. Modeled on Coinbase CDP JWT docs. First slice of "Signed host identity → RBAC". NOTE: live Q&A + gating demo blocked by the exhausted free OpenRouter model (classify RateLimitError) — see [[wiki/llm/failure-modes]].

## [2026-07-09] update | Cookie-based chat persistence for the widget (5-teammate design) → touched: [[wiki/widget/streaming-client]]
Conversation survives reloads: new widget/src/chat-store.ts (guarded cookie __copilot_chat__, base64 JSON, SameSite=Lax+Secure, 24h TTL, ~3.5KB cap newest-kept, keyed by session_ref); CopilotWidget lazy-init rehydrate (forced idle) + persist-on-settle + reset clears; transient + trailing-actionable turns dropped; rehydrated turns render through existing allowlists only. 13 tests, tsc+vitest green. On branch feature/cookie-chat-persistence. Team caveat: localStorage is the ergonomic fit (cookie rides host same-origin requests as PII, never reaches the cross-origin API); cookie used per owner request, swap confined to readRaw/writeRaw/removeRaw.
