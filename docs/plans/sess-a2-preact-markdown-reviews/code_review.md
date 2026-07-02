# Code Review

## Status
PASS

## Findings
None at CRITICAL/HIGH severity.

- **LOW** `widget/src/markdown.tsx:70-72` — `image` tokens render `token.text` (alt text) as a bare
  string, silently dropping the alt text if the image markdown has no alt (`![]()` → empty string).
  Matches plan intent ("no `<img>`, alt text only") and is covered by a test; no action needed, noting
  only as a documented edge case for follow-up if empty-alt images become a real input.
- **LOW** `widget/src/markdown.tsx:56-67` — `list` case casts `token.items as Tokens.ListItem[]`
  instead of relying on `marked`'s own narrowing; harmless (matches the discriminated `Token` union
  from `marked`'s public types) but a `todo`/task-list item's `checked`/`task` fields are silently
  ignored — fine since task lists aren't in the plan's scope, just noting for future markdown feature
  requests.

## Passing
- `widget/src/url.ts` is a verbatim, byte-for-byte move of `safeHref` out of `messages.tsx`
  (confirmed via diff) — no behavior drift.
- `widget/src/markdown.tsx` matches the plan's token-walking contract precisely: no HTML parsing, all
  user text flows through JSX text position (auto-escaped by Preact), `<a>` gated by `safeHref`
  (`javascript:`/`data:` → plain `<span>`), no `<img>`, unknown/`html` tokens fall through to a single
  `renderRaw` (escaped `<span style="pre-wrap">`) — a defensible simplification of the plan's separate
  `html`-case spec since the behavior is identical.
- Both `vite.config.ts` and `vite.config.auto.ts` alias arrays are copy-identical to the plan's spec,
  correctly ordered (specific paths like `react-dom/client` before the generic `react-dom`/`react`).
- `messages.tsx`'s `dedupeCitations` correctly does first-occurrence-wins keyed by `source`, always
  keeping citations with `source === undefined` — matches plan and is exercised by a new test with a
  duplicate source plus two sourceless citations (3 kept from 4 input).
- Verified independently (not just re-stating the prompt's claims): `npm run test` → 63/63 green,
  `npm run build` → tsc -b + both vite builds succeed, `dist/copilot-embed.iife.js` raw 70.21 kB / gzip
  23.69 kB, matching the reported before/after in README.md exactly.
- `grep -rn "dangerouslySetInnerHTML|innerHTML" src` (excluding `__tests__`) → zero hits, and the
  in-repo static-guard test (`markdown.test.tsx`) encodes the same invariant via `import.meta.glob`.
- Diff stays entirely within `widget/**` (plus the plan doc + this review dir) — no backend or
  out-of-scope files touched, consistent with the sess-a2 worktree boundary.
- All three stated deviations are legitimate and narrower than they first appear: `@types/react`/
  `@types/react-dom` are kept because `tsc` (unlike Vite) never sees the alias — it resolves
  `'react-dom/client'` in `embed.ts` against real npm packages, so real `@types/react-dom` ambient
  declarations are structurally required, not just a fallback of convenience.
- `act`/`fireEvent` re-exports from `@testing-library/preact` verified present (via `pure.mjs`,
  re-exported through `index.mjs`) and exercised successfully in `auto.test.ts`.

## Notes for follow-up
- None blocking; the two LOW items above are pre-existing scope boundaries (task-list checkboxes,
  empty alt text), not defects.
