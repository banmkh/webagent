---
type: ops
tags: [status, roadmap, branches, next-steps, sprint]
updated: 2026-11-20
status: current
sources: ["helpdesk-vault/plans/page-aware-planner-aws.md", "helpdesk-vault/plans/open-web-extension-plan.md", "helpdesk-vault/log.md"]
---

# Project status: where WebAgent is, and what comes next

**TL;DR (2026-11-20):** sprint mode. Every slice ships complete: tests, wiki and a green Docker CI gate. Nothing is demo-only.
- `v3` holds everything up to PR #31 (Vietnamese partner-KB RAG and the procedure drafter).
- A stack of **local, unpushed** branches adds four things:
  - the experiment trace log;
  - the AWS deploy kit;
  - extension PR1 (personal tokens + origin policy);
  - PR1b (accounts + quota).
- PR2, the Chrome extension itself, is **done locally** (unit, integration and e2e green).
- The AWS server exists, but the stack is stopped after an OOM incident. The fix is committed and the redeploy is pending.

## Done and merged into `v3`
- Agent core: LangGraph, the 3-tier sensitivity model, host actions and per-request tool catalogs, tool chaining, L3 challenge codes. See [[overview]].
- DOM agent with UI steps and the Host UI Guide (PR #30): [[wiki/concepts/dom-agent]].
- Vietnamese partner-KB RAG (page-aware chunks, e5-small, routed BM25) and the procedure drafter (PR #31): [[wiki/knowledge/rag-pipeline/vietnamese-retrieval]], [[wiki/concepts/procedure-drafter]].

## Local branch stack (each branch builds on the previous one; ask before pushing)

| order | branch | head | content | CI |
|---|---|---|---|---|
| 1 | `feature/trace-log` | `0dfb1f5` | PR0 experiment trace (`COPILOT_TRACE`), `/v1/events`, widget telemetry: [[wiki/ops/trace-log]] | Docker gate 821 ✓ |
| 2 | `feature/aws-deploy` | `26dba5e` | `deploy/aws` (Caddy TLS, pgvector, compose), `KB_BACKEND=memory`, models really baked into the image: [[wiki/ops/deploy-aws]] | – |
| 3 | `feature/owe-pr1` | `6987e72` | B1.0 pins of the embedded v1 path; personal `wa_pt_` tokens; principal; origin policy + sensitive-site denylist; challenge refusal; extension S3; `EMBED_BATCH_SIZE` OOM fix; memory caps; off-host image build: [[wiki/concepts/open-web-extension]] | Docker gate 981 ✓ |
| 4 | `feature/owe-pr1b` | `dba2be0` | accounts (scrypt), guest tokens, daily quota + shared guest spend cap, account history: [[wiki/concepts/open-web-extension/accounts-and-quota]] | local 1038 ✓ (Docker gate not run yet) |
| 5 | `feature/owe-pr2` | see git | B2.1 widget opt-ins; the full extension (manifest, worker, content script, loop, panel, options), shared contract fixtures, bench build, CDP e2e smoke: [[wiki/concepts/open-web-extension/extension-runtime]]; the 2026-11-20 docs reorganisation | pytest 1042 ✓, widget 230 ✓, extension 90 ✓, e2e 10/10 ✓ (Docker gate pending) |

Not in the stack:
- `feature/benchmarks` (`8bb13a8`): per-component bench B1–B7 versus baselines, off pre-merge rag-partner-kb. Still needs a rebase and a PR.
- `feature/open-web-extension`: plan documents only. They are now also in the stack.

## Infrastructure
- **AWS EC2** `i-0e3f7f89b5869008f`, ap-southeast-2 (Sydney), t3.medium, Ubuntu 26.04, 30 GB.
  - Elastic IP 15.135.180.252 (attached 2026-11-20; stable across stop/start).
  - SSH is allowed only from the operator's WARP IP. The key lives on the workstation.
  - Docker and the firewall are installed.
- **Stack state:** stopped (`copilot` and `caddy` stopped, `db` up). The OOM cause is fixed (`EMBED_BATCH_SIZE`, memory caps). Redeploy with `deploy/aws/push_image.sh`.
- Public URL: `https://15-135-180-252.sslip.io` (extension enabled with the PR2 deploy).
- The live demo stack on the workstation (steam-clone, shop, IUHCoder) is local only.

## Next tasks (in order)
1. **PR2 done locally** (2026-11-20). Remaining: Docker CI gate for PR1b+PR2.
2. **Redeploy AWS** with the PR1b+PR2 image:
   - enable `COPILOT_EXTENSION_ENABLED`;
   - set `COPILOT_EXT_SIGNUP=invite` with a fresh invite code, or create the user's account through the admin route;
   - verify `/healthz` over HTTPS, then login and quota end to end.
   - Ask the user to attach an Elastic IP first.
3. **PR3 Page Model v2:** main text, sections, facts, selection; PII masking.
4. **PR5′ answer planner:** page / kb / tool / ui_read sources and referent resolution ([[plans/page-aware-planner-aws]]).
5. **PR4 `origin_change`**, only after a discussion with the user.
6. **PR6 evaluation:** B8 page-grounded questions plus the extension harness.
7. **Housekeeping:**
   - Before pushing the stack, ask the user.
   - Rebase `feature/benchmarks`.
   - Run the security-review agent on PR1/PR1b if the user wants it.
   - Restore the steam-clone passwords (backup in `bench-results/demo-2026-11-18/`) when the user says so.

## Future (not scheduled)
- Panel background from a user-uploaded picture (colour themes shipped 2026-11-21).

## Open decisions and known issues
- PR4 (cross-origin navigation) is kept but must be discussed first.
- A domain is optional. AWS credits do not cover Route 53 registration; sslip.io gives free TLS.
- Retrieval with `DATABASE_URL` uses Pg dense-only unless `KB_BACKEND=memory`. A Postgres hybrid (tsvector BM25) is still open.
- In the local demos, "tìm game giá dưới 10 đô" was flaky and some tool results rendered as raw fields.
- The UI-loop reload problem on embedded sites (UX3) is solved by design in the extension service worker, but not in the widget.

Related: [[overview]], [[log]], [[wiki/ops/deploy-aws]], [[wiki/ops/trace-log]], [[plans/open-web-extension-plan]].
