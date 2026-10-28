import type { Turn } from './reducer'

// Chat transcript persistence in first-party Web Storage, keyed PER USER.
//
// History: this started as a `copilot_chat` cookie (capped at ~4KB — a single long answer
// overflowed it and the trim-to-fit wrote an empty transcript, wiping the chat). It moved to
// sessionStorage (no size cap, never transmitted). It now uses ONE ENTRY PER user_ref
// (`copilot_chat:<userRef>`) so each account keeps its own history: logging out no longer
// destroys a user's transcript, and logging back in restores it. Isolation is inherent — a
// load reads only that user's key — with the embedded `u` as a belt-and-suspenders check.
//
// Lifetime = localStorage: a user's transcript survives reloads, logout/login, new tabs, and a
// full browser restart — keyed per account (`copilot_chat:<userRef>`), so it returns on re-login
// and never crosses accounts. (Was sessionStorage, which cleared on tab close — users re-logging
// in after closing the tab saw an empty chat, 2026-07-16.) On a shared computer the transcript
// persists in that browser under the user's key until an explicit clear; logout still wipes it
// from view via reset().

const KEY_PREFIX = 'copilot_chat:'

// The backing store. localStorage = durable across browser restarts; swap to sessionStorage for
// history that clears on tab close. Isolated here so the choice is a one-line change.
function store(): Storage {
  return localStorage
}

function keyFor(userRef: string): string {
  return KEY_PREFIX + userRef
}

interface PersistedChat {
  u: string
  t: Turn[]
}

// assistant-streaming turns are transient (mid-flight tokens); never persist them.
function isPersistable(turn: Turn): boolean {
  return turn.role !== 'assistant-streaming'
}

// DOM-agent turns carry the user's own typed values (fill/select) in the confirm card and the
// execute descriptor's args; strip them so they never reach localStorage.
function redactUiTurn(turn: Turn): Turn {
  if (turn.role !== 'assistant') return turn
  const result = turn.result
  if (result.status === 'execute' && result.tool_name.startsWith('ui_')) {
    return { ...turn, result: { ...result, args: {} } }
  }
  if ((result.status === 'needs_confirmation' || result.status === 'needs_verification') && result.plan.ui) {
    const elements = result.plan.ui.elements.map(({ value: _value, ...rest }) => rest)
    const plan = { ...result.plan, action_args: {}, consequences: [], ui: { ...result.plan.ui, elements } }
    return { ...turn, result: { ...result, plan } }
  }
  return turn
}

// Web Storage access can throw in locked-down / partitioned embeddings (or when disabled); every
// access is guarded so a failure just degrades to no persistence rather than crashing the widget.
export function persistTurns(userRef: string, turns: Turn[]): void {
  try {
    const keep = turns.filter(isPersistable).map(redactUiTurn)
    store().setItem(keyFor(userRef), JSON.stringify({ u: userRef, t: keep }))
  } catch {
    /* no-op: persistence is best-effort */
  }
}

// Loads the transcript stored for `userRef` (empty if none). Reads only that user's key, so one
// account's history can never surface under another's.
export function loadTurns(userRef: string): Turn[] {
  try {
    const raw = store().getItem(keyFor(userRef))
    if (!raw) return []
    const parsed = JSON.parse(raw) as Partial<PersistedChat>
    if (!parsed || parsed.u !== userRef || !Array.isArray(parsed.t)) return []
    return parsed.t.filter(isPersistable)
  } catch {
    return []
  }
}

// Removes a specific user's stored transcript (used for an explicit hard-clear, not logout).
export function clearPersistedTurns(userRef: string): void {
  try {
    store().removeItem(keyFor(userRef))
  } catch {
    /* no-op */
  }
}
