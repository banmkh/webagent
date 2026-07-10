/**
 * Cookie-backed chat persistence for the widget: survive a page reload by
 * writing a capped, normalized copy of the conversation to a first-party cookie
 * and rehydrating it on mount. Mirrors the try/catch storage discipline of
 * host-context.ts — a disabled/full store degrades to in-memory only.
 *
 * NOTE (team finding): the widget runs on the HOST page origin, so this cookie
 * is auto-attached to the host's own same-origin requests (chat = PII in their
 * logs) and does NOT reach the cross-origin copilot API. localStorage is the
 * ergonomic fit here; cookie is used per the product owner's request. Swapping
 * to localStorage is a change to readRaw/writeRaw/removeRaw only.
 */

import type { Turn } from './reducer'
import type { AgentResult } from './types'

const COOKIE_NAME = '__copilot_chat__'
const SCHEMA_VERSION = 1
const MAX_TURNS = 12 // cap before the byte size-cap kicks in
const MAX_COOKIE_BYTES = 3500 // hard ~3.5KB cap on the ENCODED value
const TTL_MS = 86_400_000 // 24h, enforced on read via `ts`
const MAX_AGE_SECONDS = 86_400 // 24h, enforced by the browser via Max-Age

// Only turns that carry durable, re-renderable history. Transient turns
// (assistant-streaming, assistant-cancelled) are never persisted.
type PersistedTurn =
  | { role: 'user'; text: string }
  | { role: 'assistant'; result: AgentResult }

interface Envelope {
  v: number
  sref: string
  ts: number
  turns: PersistedTurn[]
}

// UTF-8-safe base64 — btoa/atob are Latin1-only and throw on emoji/CJK chat text.
function encodeBase64(json: string): string {
  return btoa(String.fromCharCode(...new TextEncoder().encode(json)))
}
function decodeBase64(b64: string): string {
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
  return new TextDecoder().decode(bytes)
}

// reducer Turn[] -> PersistedTurn[]: drop transient turns and any TRAILING
// unresolved actionable turn (a rehydrated live Confirm/Verify would point at a
// plan_id the backend has already expired), then cap to the last N. Exported for
// direct unit testing.
export function normalizeTurns(turns: Turn[]): PersistedTurn[] {
  let kept = turns.filter(
    (t): t is PersistedTurn => t.role === 'user' || t.role === 'assistant',
  )
  const last = kept[kept.length - 1]
  if (
    last?.role === 'assistant' &&
    (last.result.status === 'needs_confirmation' || last.result.status === 'needs_verification')
  ) {
    kept = kept.slice(0, -1)
  }
  return kept.slice(-MAX_TURNS)
}

// ---- low-level cookie primitives (the only storage-backend-specific code) ----
function writeRaw(value: string): void {
  const secure = location.protocol === 'https:' ? '; Secure' : '' // dropped on http dev
  document.cookie = `${COOKIE_NAME}=${value}; Path=/; Max-Age=${MAX_AGE_SECONDS}; SameSite=Lax${secure}`
}
function readRaw(): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${COOKIE_NAME}=([^;]*)`))
  return match ? match[1] : null
}
function removeRaw(): void {
  document.cookie = `${COOKIE_NAME}=; Path=/; Max-Age=0; SameSite=Lax`
}

// ---- public API: persist / rehydrate / clear (all guarded) ----
export function persistChat(sessionRef: string, turns: Turn[]): void {
  try {
    const envelope: Envelope = {
      v: SCHEMA_VERSION,
      sref: sessionRef,
      ts: Date.now(),
      turns: normalizeTurns(turns),
    }
    let value = encodeBase64(JSON.stringify(envelope))
    // Newest-turns-kept truncation: drop the OLDEST turn one at a time until the
    // encoded value fits the byte cap (or nothing is left to drop).
    while (value.length > MAX_COOKIE_BYTES && envelope.turns.length > 0) {
      envelope.turns = envelope.turns.slice(1)
      value = encodeBase64(JSON.stringify(envelope))
    }
    if (envelope.turns.length === 0) {
      removeRaw()
      return
    }
    writeRaw(value)
  } catch {
    /* private-browsing / disabled storage / quota — degrade to in-memory only */
  }
}

// Returns turns to seed the reducer with, or null to fall back to initialState.
// status is NOT returned — the caller forces status:'idle'.
export function rehydrateChat(sessionRef: string): Turn[] | null {
  try {
    const raw = readRaw()
    if (!raw) return null
    const env = JSON.parse(decodeBase64(raw)) as Envelope
    if (env.v !== SCHEMA_VERSION) return null // schema drift -> discard
    if (env.sref !== sessionRef) return null // stale session -> discard
    if (typeof env.ts !== 'number' || Date.now() - env.ts > TTL_MS) return null // expired
    if (!Array.isArray(env.turns)) return null
    // Re-run normalization defensively on untrusted input (attacker-writable cookie).
    const turns = normalizeTurns(env.turns as Turn[])
    return turns.length > 0 ? turns : null
  } catch {
    // corrupt / forged / undecodable cookie -> fail closed
    try {
      removeRaw()
    } catch {
      /* noop */
    }
    return null
  }
}

export function clearChat(): void {
  try {
    removeRaw()
  } catch {
    /* noop */
  }
}
