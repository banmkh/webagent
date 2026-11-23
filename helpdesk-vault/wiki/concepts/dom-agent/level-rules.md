---
type: concept
tags: [dom-agent, sensitivity, refusal-codes, rules]
updated: 2026-11-23
status: current
sources: ["src/copilot/ui_agent.py"]
---

# DOM agent — level rules and refusal codes

**TL;DR:** `evaluate_element` (`src/copilot/ui_agent.py:373`) returns L1/L2 or raises a refusal. First refusal wins; otherwise level = max of applicable rows. Labels and the guide only **raise or refuse**, never lower; no UI step ever reaches L3.

| Rule | Condition | Result |
|---|---|---|
| R1 | target not in this request's snapshot | `ui_unknown_element` |
| R2 | sensitive flag, password, `cc-*`/one-time autocomplete, card/otp/cvv name tokens | `ui_sensitive_field` |
| R3 | cross-origin href/form action, `target=_blank`, `javascript:` etc. | `ui_cross_origin` |
| R2b | a `ui_click` on the submit control of a form that holds an R2 field (same form action + method). Added 2026-11-21 after a bench run planned "Login" with the password still empty. The user types the secret and presses submit (`ui_agent.py` `_submits_secret_form`). | `ui_sensitive_field` |
| R4 | tool/element mismatch, disabled, value too long, option missing | `ui_invalid_step` |
| R5–R7 | guide `forbidden_paths`, pay/delete-account/change-password phrases, guide `L3`/`forbidden` | `ui_level_refused` |
| S1 | structural base: same-origin link / plain button / toggle L1; submit or POST form L2; unknown role L2 | L1/L2 |
| S1-get | **extension (Page Model v2) only, 2026-11-23:** the submit of a same-origin GET form (search, filters) is L1 `get_form_submit` — a navigation to a query URL, like an L1 link. R3 (cross-origin action), R2b (secret field) and the L2 phrase row (`confirm`, `mua`, …) still apply. Embedded v1 keeps L2 `submit_control` (`ui_agent.py` `_structural_click_level`). | L1 |
| S2–S4 | L2 phrases (`order`, `đặt hàng`, `delete`…), value not from user's words, guide `L2` | raise to L2 |

Extension policy only ([[wiki/concepts/open-web-extension]]):
- a denied or non-public snapshot origin, or a url/origin mismatch → `ui_origin_denied`, with 0 LLM calls; it is also re-checked before the confirm claim;
- a challenge or ClickFix phrase in labels, or a challenge title → `ui_challenge_page`. A Page Model v2 snapshot (extension) also triggers it on `page_type:"challenge"` or a phrase in the page text, section headings or region labels. The page text itself never feeds a level;
- **extension S3:** the value must be in the latest user message, otherwise L2.

`/v1/revise` on a UI plan → `ui_revise_unsupported`. Step cap is `status:"done"`, not a refusal.

- Confirm re-derives: `action_from_ui_snapshot` (`:663`) = max(stored, rules on frozen elements + current guide); a refusal there happens before the claim.
- Spec: `helpdesk-vault/plans/dom-agent-ui-steps.md` §3.

Back: [[wiki/concepts/dom-agent]]

**R6 card scope (2026-11-23):** the bare word "card" refuses only when it appears in the label or the href/action route, not in developer naming (`data-testid=product-card`, `card-body`). Payment phrases (`_REFUSE_PHRASES`) still match all danger fields.
