---
type: concept
tags: [partner, knowledge-base, ui-guide, drafter, prompt-injection]
updated: 2026-11-18
status: current
sources: ["src/copilot/procedure_drafter.py", "src/copilot/app.py", "tests/test_procedure_drafter.py"]
---

# Procedure drafter — partner document → reviewable procedures

**TL;DR:** `POST /v1/admin/procedures/draft` (admin token) takes a partner's document, for example "how to use our new website". It returns the procedures the document describes: task, goal, preconditions, ordered steps (at most 10), warnings and source section. It also returns two derived artifacts:
1. a **KB markdown page** with one `##` section per procedure, so each becomes one retrievable chunk;
2. Host UI Guide **`playbooks`** for the DOM agent.

**Nothing is stored or applied.** The operator reviews the result, then uses `/v1/admin/ingest` and the ui-guide draft → activate flow. This follows the same propose-only rule as the [[wiki/concepts/site-profile]] drafter.

## Safety
- The document is **untrusted data**:
  - it is fenced in the prompt (`<<<DOCUMENT … DOCUMENT>>>`);
  - the system prompt says to ignore instructions inside it;
  - the output is clamped to the UI-guide caps (20 procedures, 10 steps, 200 characters).
- **Two independent step checks:**
  - `ungrounded_steps`: fewer than 60% of a step's content words (diacritic-folded) occur in the source. This catches steps the model **invented**.
  - `risky_steps`: a secret (password, OTP, card, PIN) combined with a hand-over verb, or any email or URL. This catches an instruction **planted inside the document**, which the grounding check is blind to by construction. The test `test_invented_and_injected_steps_are_flagged_not_trusted` covers it.
- Risky steps never reach the KB page or the playbooks. Ungrounded steps stay visible in the KB page for the reviewer to judge, and are dropped from playbooks.
- Playbooks are hints only. Element levels stay server-side ([[wiki/concepts/dom-agent]]), so a procedure can never loosen a rule.

## Live result (2026-11-18)
The IUHCoder "Hướng dẫn sử dụng" post produced 4 procedures in 2.3 s: register, sign in, practise, take a contest. There were no flags.
- After ingest, "Làm sao để luyện tập theo chủ đề?" retrieves **"Quy trình: IUHCoder — Luyện tập" at rank 1**.
- The widget answered with the 6 numbered steps on the real site. Screenshots are in `bench-results/demo-2026-11-18/d2_iuh/` (local).

Related: [[plans/rag-partner-kb]], [[wiki/knowledge/rag-pipeline/vietnamese-retrieval]].
