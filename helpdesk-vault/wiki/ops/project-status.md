---
type: ops
tags: [status, roadmap, branches, next-steps, sprint]
updated: 2026-12-10
status: current
sources: ["helpdesk-vault/plans/page-aware-planner-aws.md", "helpdesk-vault/plans/open-web-extension-plan.md", "helpdesk-vault/log.md"]
---

# Project status: where WebAgent is, and what comes next

**TL;DR (2026-11-21).** The project is in sprint mode: every slice ships complete, with tests, wiki and a green Docker CI gate. Nothing is demo-only.
- **Extension:** the open-web Chrome extension is complete and running against the **AWS server**:
  - PR1, PR1b and PR2;
  - PR3 Page Model v2 (the agent reads the page);
  - PR5′ answer planner (answers from the page with citations);
  - a redesigned panel with colour themes and per-account site permissions.
- **Branches:** all of this is on local, unpushed branches (ask before pushing).
- **Benchmark:** the first live run scored 55/70 for $0.057. After PR3/PR5′ (server `f31e59d`) the score is **92/95 for $0.047**:
  - page questions 25/25 + abstain 5/5;
  - next-page 10/10;
  - hand-off 7/10, open bugs listed in [[wiki/concepts/open-web-extension/extension-runtime]].

## Done and merged into `v3`
- Agent core: LangGraph, the 3-tier sensitivity model, host actions and per-request tool catalogs, tool chaining, L3 challenge codes. See [[overview]].
- DOM agent with UI steps and the Host UI Guide (PR #30): [[wiki/concepts/dom-agent]].
- Vietnamese partner-KB RAG and the procedure drafter (PR #31): [[wiki/knowledge/rag-pipeline/vietnamese-retrieval]], [[wiki/concepts/procedure-drafter]].

## Local branch stack (each branch builds on the previous one; ask before pushing)

| order | branch | head | content |
|---|---|---|---|
| 1 | `feature/trace-log` | `0dfb1f5` | PR0 experiment trace: [[wiki/ops/trace-log]] |
| 2 | `feature/aws-deploy` | `26dba5e` | the `deploy/aws` kit: [[wiki/ops/deploy-aws]] |
| 3 | `feature/owe-pr1` | `6987e72` | personal tokens, origin policy, denylist, embedded-path pins: [[wiki/concepts/open-web-extension]] |
| 4 | `feature/owe-pr1b` | `dba2be0` | accounts, guests, quota, history: [[wiki/concepts/open-web-extension/accounts-and-quota]] |
| 5 | `feature/owe-pr2` | `7e0728b`+ | everything since; details below |

`feature/owe-pr2` (worktree `.claude/worktrees/owe-pr2`) holds:
- **PR2:** extension runtime + e2e: [[wiki/concepts/open-web-extension/extension-runtime]].
- **Deploy fixes:** Elastic IP, SSM access, Caddy without an ACME email, writable log volume.
- **Behaviour fixes:**
  - DOM-ready navigation;
  - the next-page repeat guard;
  - panel reconnect after the idle worker stops;
  - the stale-spread race.
- **PR3:** [[wiki/concepts/open-web-extension/page-model]].
- **PR5′:** [[wiki/concepts/answer-planner]].
- **UI:** redesign, colour themes, per-account site allow list.
- **Last local check:** pytest 1106, widget 230, extension 130, e2e 10/10.
- **Docker gate:**
  - passed at `77b1ef8` (1054) and `c8df65e` (1041), both deployed;
  - `7e0728b` (PR3 + PR5′) was re-running at the time of writing. The previous attempt failed only on an environment-dependent test, which is now fixed.

Not in the stack: `feature/benchmarks` (`8bb13a8`, B1–B7, needs a rebase).

## Infrastructure
> **2026-12-08:** the AWS account below is locked and the server moved to a LAN WSL host behind a Cloudflare quick tunnel, together with the ShopTest widget demo: [[wiki/ops/hosting-wsl-tunnel]]. The AWS details are kept as history.

- **AWS EC2** `i-0e3f7f89b5869008f`, ap-southeast-2, t3.medium, Ubuntu 26.04, 30 GB.
  - **Address:** Elastic IP `15.135.180.252`, serving `https://15-135-180-252.sslip.io` (Caddy + Let's Encrypt).
  - **Operator access:** `ssh webagent` via **SSM Session Manager**: instance role `webagent-ec2`, workstation IAM user `webagent-cli` (Start/Stop allowed on this instance). There is no inbound 22.
  - **Server env:** the extension, UI agent, invite signup (the code exists only in `.env.prod`) and guests (20/day, $0.50/day cap) are on. `EVAL_ENABLED=false`.
  - **LLM:** OpenRouter (`glm-4.7-flash`, Gemma free for classify). Bedrock was not usable on the free tier.
- **Accounts:**
  - the user's account `banmkh` (password handed over in chat, not stored);
  - a `bench` account (1000/day); its token file lives in the session scratchpad, recreate it if lost.
- **Deploy:** `SSH_KEY=… HOST=webagent bash deploy/aws/push_image.sh` (build + Docker gate locally, ship, restart).
- **Extension build for the user:** `/home/bd/Downloads/webagent-extension` (prod, default backend = AWS).

## Next tasks (in order)
1. **Done 2026-11-22:**
   - the hand-off fix (bench 94/95, hand-off 10/10);
   - B8 (`bench/results/2026-11-21-b8/REPORT.md`): ours 100%, page-blind 0% answerable; page-dump ties on short pages.

   Open items:
   - a flaky nav-detection miss in `internet_nav_multi`;
   - a harder B8 revision: long pages, injection, multi-turn, KB / linked page.

   About $0.21 of the $1 approval is spent.
2. **Server is STOPPED.** Start it with `aws ec2 start-instances --instance-ids i-0e3f7f89b5869008f --region ap-southeast-2`. The Elastic IP is kept, and the stack restarts on boot.
3. **PR4 `origin_change`:** discuss with the user first.
4. **Housekeeping:**
   - ask before pushing the stack;
   - rebase `feature/benchmarks`;
   - offer a security review of PR1–PR5′;
   - remove the `pgtest-owe` container;
   - restore the steam-clone passwords when asked.

## Future (not scheduled)
- Panel background from a user-uploaded picture (colour themes shipped 2026-11-21).

## Open decisions and known issues
- PR4 (cross-origin navigation) is kept but must be discussed first.
- A domain is optional. AWS credits do not cover Route 53 registration; sslip.io gives free TLS.
- Retrieval with `DATABASE_URL` uses Pg dense-only unless `KB_BACKEND=memory`. A Postgres hybrid (tsvector BM25) is still open.
- In the local demos, "tìm game giá dưới 10 đô" was flaky and some tool results rendered as raw fields.
- The UI-loop reload problem on embedded sites (UX3) is solved by design in the extension service worker, but not in the widget.

Related: [[overview]], [[log]], [[wiki/ops/deploy-aws]], [[wiki/ops/trace-log]], [[plans/open-web-extension-plan]].
