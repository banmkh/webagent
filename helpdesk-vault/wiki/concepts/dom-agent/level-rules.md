---
type: concept
tags: [dom-agent, sensitivity, refusal-codes, rules]
updated: 2026-12-02
status: current
sources: ["src/copilot/ui_agent.py", "src/copilot/guardrails.py", "src/copilot/graph.py"]
---

# DOM agent — level rules and refusal codes

**TL;DR:** `evaluate_element` (`src/copilot/ui_agent.py:508`) returns L1/L2/L3 or raises a refusal. First refusal wins; otherwise level = max of applicable rows. Labels and the guide only **raise or refuse**, never lower.

> **Changed 2026-11-29 (owner decision).** Payment, password-change and delete-account steps (R6) and guide `L3` entries (R7) used to refuse with `ui_level_refused`. They are now **L3**: the card asks the user to type the **fixed code `000000`** (`guardrails.UI_L3_CODE`), in every environment, dev or prod. This is a typed confirmation that anyone can know, **not a second factor**; the host-delivered challenge stays the only real second factor (API path, [[wiki/security/sensitivity-model]]). Secret fields (R2/R2b), cross-origin (R3), forbidden paths (R5) and guide `forbidden` still refuse.

| Rule | Condition | Result |
|---|---|---|
| R1 | target not in this request's snapshot | `ui_unknown_element` |
| R2 | sensitive flag, password, `cc-*`/one-time autocomplete, card/otp/cvv name tokens | `ui_sensitive_field` |
| R3 | cross-origin href/form action, `target=_blank`, `javascript:` etc. Extension (v2) only, 2026-12-03: a same-origin `<a target=_blank>` outside a form is allowed and opens in the current tab | `ui_cross_origin` |
| R2b | a `ui_click` on the submit control of a form that holds an R2 field (same form action + method). Added 2026-11-21 after a bench run planned "Login" with the password still empty. The user types the secret and presses submit (`ui_agent.py` `_submits_secret_form`). | `ui_sensitive_field` |
| R4 | tool/element mismatch, disabled, value too long, option missing. Extension (v2) only: `ui_fill` also fits a slider, with a plain number (else `slider_value`), at the level of a text fill; confirm re-runs the v2 rules through `page_v` in the frozen spec (2026-12-02) | `ui_invalid_step` |
| R5, R7-forbidden | guide `forbidden_paths`, guide `forbidden` element | `ui_level_refused` |
| R6, R7-L3 | pay/payment/thanh toán, change password/đổi mật khẩu, delete/remove/close account, "card" the user sees; guide `L3` element | **L3** (`danger_l3:<phrase>` / `guide:L3`); confirm needs `000000` |
| S1 | structural base: same-origin link / plain button / toggle L1; submit or POST form L2; unknown role L2 | L1/L2 |
| S1-get | **extension (Page Model v2) only, 2026-11-23:** the submit of a same-origin GET form (search, filters) is L1 `get_form_submit` — a navigation to a query URL, like an L1 link. R3 (cross-origin action), R2b (secret field) and the L2 phrase row (`confirm`, `mua`, …) still apply. Embedded v1 keeps L2 `submit_control` (`ui_agent.py` `_structural_click_level`). | L1 |
| S2–S4 | L2 phrases (`order`, `đặt hàng`, `delete`…), value not from user's words, guide `L2` | raise to L2 |

Extension policy only ([[wiki/concepts/open-web-extension]]):
- a denied or non-public snapshot origin, or a url/origin mismatch → `ui_origin_denied`, with 0 LLM calls; it is also re-checked before the confirm claim;
- a challenge or ClickFix phrase in labels, or a challenge title → `ui_challenge_page`. A Page Model v2 snapshot (extension) also triggers it on `page_type:"challenge"` or a phrase in the page text, section headings or region labels. The page text itself never feeds a level;
- **extension S3:** the value must be in the latest user message, otherwise L2.

`/v1/revise` on a UI plan → `ui_revise_unsupported`. Step cap is `status:"done"`, not a refusal.

- Confirm re-derives: `action_from_ui_snapshot` (`:954`) = max(stored, rules on frozen elements + current guide); a refusal there happens before the claim. A stored L1/L2 step whose element now matches a guide `L3` entry is raised to L3 and then needs the code.
- **L3 confirm** (`graph.run_confirm`, branch `action.adapter == "ui"`): `FixedCodeVerifier(UI_L3_CODE)` checks the code **before** the claim (constant-time, inner whitespace ignored). A wrong code → `blocked verification_failed`, the plan stays pending; at `COPILOT_VERIFY_MAX_ATTEMPTS` the plan is burnt → `verification_locked`. No host challenge is minted for a page step (`app._chat_and_persist`); the card carries `verification_channel:"ui_fixed_code"`.
- Clients: the extension panel shows a "Critical step (L3)" card with a code box (`extension/src/panel-view.ts` `renderCard`, loop phase `CARD` with `card.verify`); the code rides only on the confirm command, never on stored loop state. The embedded widget reuses its Verify card (`widget/src/messages.tsx` `NeedsVerification`, no Edit for a page step) and resumes the UI loop after the confirm.
- Spec: `helpdesk-vault/plans/dom-agent-ui-steps.md` §3.

Back: [[wiki/concepts/dom-agent]]

**R6 card scope (2026-11-23):** the bare word "card" counts (L3 since 2026-11-29) only when it appears in the label or the href/action route, not in developer naming (`data-testid=product-card`, `card-body`). Payment phrases (`_REFUSE_PHRASES`) still match all danger fields.
