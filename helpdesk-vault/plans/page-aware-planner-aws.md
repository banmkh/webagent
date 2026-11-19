# Plan: Page-aware WebAgent extension + answer planner, served from AWS

## Context
Live demos on IUHCoder showed the core gap: question answering is **page-blind**.
- `retrieve.py` deliberately never reads `page_url` or page content.
- The widget snapshot (`DomSnapshotModel`, `src/copilot/ui_agent.py:116`) carries only the URL, the title and interactive elements.
- So "contest này diễn ra khi nào?" on a contest page, or "bài nào cùng dạng?" on a problem page, can't be resolved. Each new case would need hand-written prompt rules.

What the user wants:
1. The agent **perceives the current page**.
2. A **clear planner** covers answering as well as acting.
3. The product ships as a **Chrome extension** that any user can install, talking to a **WebAgent server on AWS**.

The base is the approved open-web-extension plan, rev 2 (`.claude/worktrees/open-web-extension/helpdesk-vault/plans/open-web-extension-plan.md`, PR1–PR6, 35 review changes). This plan keeps that plan's security core, replaces its PR5 ("page replaces KB", decision A6) with a multi-source **answer planner**, and adds a **deploy PR** for AWS.

## Decisions (user, 2026-11-20)

**Hosting**
- **AWS shape:** 1 EC2 instance (t3.small, upgrade to medium if embeddings need RAM) running Docker Compose with `copilot`, Postgres + pgvector and Caddy (TLS).
- **Domain:** AWS credits **do not pay** for Route 53 domain registration. That fee (about $13–15/yr) is billed separately. Hosted zones and queries are covered.
  - Recommended default, $0: an Elastic IP plus a free `<ip>.sslip.io` name (or DuckDNS), with Caddy fetching a Let's Encrypt certificate. TLS runs end to end.
  - A Route 53 domain can replace it later; only the Caddyfile host changes.
  - Fallback: CloudFront's default `*.cloudfront.net` HTTPS in front of EC2.
- **Access:** an admin mints personal `wa_pt_` tokens (PR1 contract). There is no self sign-up.
  - The user creates the EC2 instance and gives Claude SSH access (a key on this machine). Claude installs and deploys.
- **Page content may go to the LLM:** on by default.
  - It is masked: inputs, password and card fields, PII per plan §3.4.
  - It is never logged.
  - The user can turn it off per site from the side panel.
- **PR4 `origin_change`:** keep it, but it has its own discussion gate before any code (thesis-level project, risk to be discussed).

## Architecture

```
Chrome extension (side panel + content script + service worker)
  └─ HTTPS + Bearer wa_pt_… ──► Caddy (TLS) ─► copilot FastAPI (AWS EC2) ─► OpenRouter
                                                  └─ Postgres+pgvector (tokens, plans, KB, profiles)
Embedded hosts (steam-clone, shop) keep using the same server with their service token.
```

- The extension calls from the service worker, which has the server in `host_permissions`, so there is no CORS change.
- The server URL and the token are entered once in the extension options.

## PR sequence
Each PR branches off `v3` (pull first; PR #31 is merged). Before PR1, commit the open-web-extension worktree's uncommitted plan files on `feature/open-web-extension` and rebase onto `v3`.

### PR0: Experiment trace log (added 2026-11-20; user: "log everything during testing")
- `COPILOT_TRACE=off|meta|content|full` plus `COPILOT_TRACE_LOG`.
- Events: HTTP middleware, one per node, one per LLM call.
- `/v1/events` client telemetry: widget `data-telemetry="on"` now, extension later.
- `/v1/admin/traces` and `scripts/trace_view.py` for reading back.
- Secrets are masked at every level.
- Wiki: `wiki/ops/trace-log.md`.

### PR1: Identity, token store, origin policy (unchanged from plan rev 2, §PR1 and §3.1–3.3)
- Includes `principal.py`, `token_store.py` (Pg), `extension_admin.py`, `ui_origin.py` and the sensitive-host denylist.
- Required for AWS: this is what lets strangers' browsers authenticate safely.

### PR1b: Extension accounts and free quota (added 2026-11-20; user agreed)
- **Guest:**
  - the extension provisions its own anonymous device token (`POST /v1/ext/anonymous`), with a per-IP cap on tokens minted per day;
  - a small daily quota (default 20 requests, about $0.01), plus a global cap on guest spend;
  - history stays local (`chrome.storage`).
- **Account:**
  - email + password (bcrypt) → `POST /v1/ext/register` or `/login` → a personal `wa_pt_` token in the PR1 store;
  - a larger quota (default 200/day, adjustable by the admin);
  - server-side history: `GET/DELETE /v1/ext/history`.
- **Quota mechanics:**
  - counters live in Postgres so they survive restarts;
  - an exhausted quota returns 429 `quota_exceeded` with the reset time;
  - trace events carry the token or account id.
- Google sign-in and magic links are deferred.

### PR-D: AWS deploy (new; can start right after PR1)
Files:
- `deploy/aws/docker-compose.prod.yml`: copilot, `pgvector/pgvector:pg16` and caddy, with named volumes.
- `deploy/aws/Caddyfile`.
- `deploy/aws/bootstrap.sh`, idempotent: Docker install, swap file, ufw on 22/80/443.
- `deploy/aws/deploy.sh`: rsync or pull, then `docker compose up -d --build`, then a health check.
- `deploy/aws/.env.prod.example`.
- `docs/deploy-aws.md`: the runbook.

Contents:
- **Image:** bake `intfloat/multilingual-e5-small` into the image (today's `Dockerfile:14` bakes bge-small; PR #31 made e5 the default).
- **Server config:**
  - `COPILOT_DEV_MODE=false`;
  - `DATABASE_URL`, so `PgPlanStore` (`store.py:170`) replaces the in-memory store;
  - `COPILOT_EXTENSION_ENABLED=true`;
  - a strong `COPILOT_SERVICE_TOKEN`, admin token and verify pepper;
  - rate limits per token (§3.8).
- **Hardening:**
  - require IMDSv2 and block `169.254.169.254` from the crawler; keep the existing SSRF guard;
  - the security group allows only 22 (user IP), 80 and 443;
  - the OpenRouter key has a hard spend limit;
  - an AWS Budget alarm fires at $20.
- **Operations:**
  - Logs go to `docker logs` plus `COPILOT_USAGE_LOG` (cost per request).
  - A nightly `pg_dump` cron.
- Claude runs bootstrap and deploy over SSH only after the user hands over host and key.
- Never commit secrets. `.env.prod` lives only on the server.

### PR2: Extension shell and loop (plan rev 2 §PR2), plus server-URL/token options page

### PR3: Page Model v2 (plan rev 2 §PR3), plus perception extras
Additive, still capped by `MAIN_TEXT_MAX_CHARS`:
- `facts`: up to 20 `{kind, label, value}` from `<time datetime>`, JSON-LD (`Event`, `Product`, `Article`), `<dl>`/key-value table rows, and breadcrumb or tag chips;
- `selection`: the text the user highlighted, up to 500 characters;
- a richer `page_type` heuristic.

Everything stays inside the nonce fence as untrusted data.

### PR5′: Answer planner (replaces plan rev 2 PR5 and decision A6)
**Goal:** one general mechanism instead of per-case prompts. Planning is merged into the existing classify call, so simple questions still cost 1 LLM call to plan and 1 to answer.

1. **Plan schema.** `classify_node` (`nodes/classify.py:111`) emits, for `category=="question"`:
   ```json
   {"answer_plan": {
     "referents": [{"mention": "contest này", "resolved": "Khai Xuân 2026", "from": "page:title"}],
     "standalone_query": "Cuộc thi Khai Xuân 2026 diễn ra khi nào, ở đâu?",
     "steps": [{"source": "page|kb|tool|ui_read", "query": "...", "tool": "", "ref": ""}]}}
   ```
   - Steps are limited to 3.
   - The sources offered are only those available: `page` when a v2 page is present; `kb` when the site has a KB/profile; `tool` limited to the L1 tools in the catalog; `ui_read` only in the extension loop, as a same-origin navigation.
   - A **validator** (`nodes/answer_plan.py`, new) drops unknown sources, non-L1 tools and refs not in the snapshot. Invalid or empty → fall back to today's path: `kb` with `fallback_query` (`history.py`).
2. **Executor** (`answer_plan.py`). Each step collects evidence items with ids:
   - `page`: rank the page sections and facts against `standalone_query`, reusing the BM25/fold helpers from `knowledge/` → `[pN]`.
   - `kb`: `KnowledgeStore.search(standalone_query)` → `[kN]`.
   - `tool`: the L1 tool through the existing plan → guard → execute path, so `host_delegated` and dispatch behave the same → `[tN]`.
   - `ui_read`: the server returns one L1 `ui_click` step, stores `pending_question` in the loop state, answers on the next snapshot, then continues with the remaining steps.
3. **Generate.** Extend `generate._build_messages` (`nodes/generate.py`) to take mixed evidence:
   - the answer must come only from the evidence, citing `[pN]`/`[kN]`/`[tN]`;
   - otherwise reply `<ABSTAIN>`;
   - citations are filtered to valid ids, using the page_citations logic from plan §3.7.
   - The critic is unchanged and gated by `EVAL_ENABLED`.
4. **State.** `state.py` gains `answer_plan`, `evidence` and `pending_question`, all EPHEMERAL and never logged (page text included).
5. **Embedded widget reuse.**
   - The page model module is shared.
   - The widget opts in via `data-page-context="on"` in a later small PR.
   - Off by default for embedded hosts, which preserves the off-mode parity claim.

### PR4: `origin_change` (plan rev 2 §PR4), after a discussion gate
- Order: after PR5′.
- Before coding, review together: threat model, card UX, the `named_by_user` warning, permission revocation.

### PR6: Evaluation
- The extension harness from plan rev 2 §4 goes under `bench/ext/`, to avoid clashing with the B1–B7 suite already in `bench/` on `feature/benchmarks`.
- **New B8, "page-grounded questions":** fixture pages (contest, problem with tags, product, article) with deictic and related questions, plus unanswerable ones.
- Methods compared:
  - page-blind (today);
  - page text without the planner;
  - planner without the page;
  - planner + page (ours);
  - each × 3 models.
- Metrics: answer accuracy, referent accuracy, abstain-on-unanswerable, evidence-id validity, LLM calls, $/request.
- Reuse `bench/common.py`: Wilson, McNemar, `usage.cost`, budget ledger.
- Budget ≤ $0.30.

## Invariants (must not weaken)
- Level non-downgrade, IDOR rejection, re-derive on confirm, single-use claim, L3 second factor.
- The answer plan can only **read**. `tool` steps are restricted to server-registered L1 tools, and `ui_read` to a server-evaluated L1 same-origin click.
- Page text, facts and selection are untrusted data: inside the nonce fence, never instructions, never able to change a level or a source list.
- A personal principal never gets `policy=None`; the denylist is enforced before upload and on the server.
- Challenge pages or CAPTCHAs → hand off to the user, never bypass.

## Reuse
- `ui_agent.parse_snapshot` and `render_snapshot_note` (nonce fence).
- `ui_page_model.py` (PR3).
- `KnowledgeStore.search` and `knowledge.chunker.display_title`.
- `generate._ABSTAIN_SENTINEL`.
- `history.fallback_query` and `is_followup`.
- `chain.tool_results_note`.
- `llm` usage metering (`usage.cost`).
- `store.PgPlanStore`.
- `bench/common.py`.

## Verification
- Every backend batch: `PYTHONPATH=src /home/bd/git/helpdesk/.venv/bin/pytest -q`, kept green. Docker builder-stage pytest at the end of each PR.
- PR5′ unit tests (mocked LLM):
  - referent resolution from title and facts;
  - the validator drops bad sources and non-L1 tools;
  - each source gives correct evidence ids;
  - an invalid id is dropped from citations;
  - empty evidence → abstain with 0 extra LLM calls;
  - an injection in page text cannot add a tool step or a non-read step;
  - page text is never logged (caplog + usage log).
- Extension: `npm test && npm run build`, plus the content-script no-ESM check (plan §1).
- AWS:
  - `curl https://<host>/healthz`;
  - mint a token via the admin route;
  - load the unpacked extension, then on IUHCoder ask "contest này diễn ra khi nào?" on a contest page, and on a problem page ask "bài nào cùng dạng?" (expect `ui_read` to open the tag listing, read-only);
  - check `COPILOT_USAGE_LOG` cost per request;
  - confirm that 401 and 429 behave as specified.
- B8 report → `bench/results/<date>/REPORT.md` → slides and wiki.
- Wiki every PR:
  - new `wiki/concepts/answer-planner.md` and `wiki/ops/deploy-aws.md`;
  - update the open-web-extension hub, `index.md` and `log.md`.
