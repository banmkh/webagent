---
type: plan
tags: [plan, roadmap, rag, ux, extension, demo]
updated: 2026-11-18
status: consolidated from the user's requests on 2026-11-18
---

# Master plan, 2026-11-18 — everything the user asked for today

## A. Decisions already made today
| # | Topic | Decision |
|---|---|---|
| A1 | Open-web extension (`open-web-extension-plan.md`) | keep the `tabs` permission · **6 PRs** · bench cap raised to **$2** ($0.40/model, $0.02/run) · **log the cost of every request** |
| A2 | Smooth / friendly agent (`ux-smooth-agent.md`) | UX1 honest summary + vi/en strings · UX2 Stop/progress/continue/handoff · UX3 suggestion chips + reload resume · UX4 skip-the-"done"-call A/B — Q1–Q3 **yes**, Q4 (usability study) **deferred** |
| A3 | Priority | **RAG first** (thesis polish), then UX1–UX3, then extension PR1 |
| A4 | Overnight authority | local commits only (no push/PR/merge) · RAG ≤ $1, UX/DOM ≤ $0.5 · self-authored VI corpus · multi-model embedding bench |

## B. New work streams requested today
1. **Partner Knowledge Base (RAG)** — `rag-partner-kb.md`. A cooperating site hands us its data; we store it per partner and answer its users from it.
   - R1 retrieval quality: multilingual embeddings, contextual headers, hybrid BM25, reranker, calibrated abstain. **Measured.**
   - R2 partner data plane: tenant-scoped keys, RLS, ingest channels, delete/export, unanswered-question log.
   - R3 RAG ↔ actions.
2. **Procedure agent (new)** — a specialised drafter that turns a partner's document (e.g. "how to use our new website") into **structured procedures**: task, goal, preconditions, numbered steps, warnings, source section.
   - Every step is checked for grounding against the source.
   - The output is a **draft** for human review, then activation, as with the site profile.
   - Two outputs: (a) procedure pages ingested into the partner KB for RAG; (b) Host UI Guide `playbooks` for the DOM agent (tighten-only).
3. **Real-site testing**:
   - **oj.iuhcoder.com** (school site, test account, **read-only**: no submissions, no profile edits);
   - non-bot-protected practice sites (books.toscrape.com, quotes.toscrape.com, the-internet.herokuapp.com, the demo shop);
   - measure effectiveness per site and per model, and **cost per request** (OpenRouter billed `usage.cost`).
4. **Demo this afternoon**:
   - headless runs that **save screenshots of every step**, for the advisor;
   - then **update the slides**.

## C. Today's order (to make the afternoon demo)
1. ✅ Per-request billed cost in the backend (`7c75403`).
2. ✅ Corpora + golden sets: Mây Fashion (35 pages / 125 Q) and IUHCoder public pages (42 pages / 52 Q, local only).
3. ⏳ Retrieval ablation (offline, $0) → choose the configuration.
4. R1 in product code (chunker fix, contextual header, query/passage prefixes, multilingual default) + tests → local commit.
5. Procedure agent + admin endpoint + tests → local commit.
6. E2E answer accuracy + **$ per request** for 2–3 models (≤ $1).
7. Demo runs with screenshots:
   - D1 Mây shop: Vietnamese Q&A from the partner KB + one DOM action;
   - D2 IUHCoder: procedure extraction from "Hướng dẫn sử dụng", then Q&A and read-only navigation on the real site;
   - D3 multi-site DOM table: success, steps, $ per request.
8. Update both decks with the numbers + screenshots.

## D. After the demo
UX1 → UX2 → UX3 (with extension PR1 in parallel) → extension PR2 → UX4 → extension PR3–PR6 → R2 partner data plane → R3.
