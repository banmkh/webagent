// Messages between the service worker (SW), the content script (CS) and the side panel.
// The CS accepts messages only from this extension's own pages/SW (never a tab) carrying the
// current loop nonce; the panel talks to the SW over a named port.
import type { DomSnapshot } from '../../widget/src/dom-snapshot'

export type Effect = 'none' | 'dom' | 'url' | 'value'

export type CsRequest =
  | { kind: 'init'; nonce: string }
  // fresh: the step before this one opened a page, so an almost empty one is given time to fill
  | { kind: 'snapshot'; nonce: string; query?: string; pageText?: boolean; fresh?: boolean }
  | {
      kind: 'exec'
      nonce: string
      tool: string
      args: Record<string, unknown>
      frozen?: Array<[string, string]>
      allowCrossOriginTo?: string
    }
  | { kind: 'arrive'; nonce: string } // a page was just opened: answer when its content is there
  | { kind: 'settle'; nonce: string; quietMs?: number; maxMs?: number; hint?: Effect }

export interface ChallengeInfo {
  reason: 'challenge' | 'clickfix'
  detail: string
}

export type CsResponse =
  | { ok: true; kind: 'init' }
  | { ok: true; kind: 'snapshot'; payload: DomSnapshot; challenge: ChallengeInfo | null }
  | { ok: true; kind: 'exec'; result: { ok: boolean; outcome: string; abort?: string } }
  | { ok: true; kind: 'arrive' }
  | { ok: true; kind: 'settle'; effect: Effect; url: string }
  | { ok: false; error: 'bad_sender' | 'bad_nonce' | 'no_snapshot' | 'invalid' }

// ── panel ⇄ service worker ────────────────────────────────────────────────────

export type PanelCommand =
  | { type: 'hello'; tabId?: number }
  | { type: 'start'; text: string; tabId: number; runId?: string }
  | { type: 'confirm'; code?: string }
  | { type: 'cancel' }
  | { type: 'resume' }
  | { type: 'stop' }
  | { type: 'login'; username: string; password: string }
  | { type: 'register'; username: string; password: string; inviteCode: string }
  | { type: 'guest' }
  | { type: 'logout' }
  | { type: 'history' }
  | { type: 'clearHistory' }
  | { type: 'granted'; origin: string }
  | { type: 'site'; tabId?: number }
  | { type: 'pageText'; origin: string; on: boolean }
  | { type: 'feedback'; turnId: string; rating: Rating; reasons: FeedbackReason[]; note: string; context?: boolean }

export type StopReason =
  | 'done'
  | 'step_limit'
  | 'no_effect'
  | 'origin_left'
  | 'origin_denied'
  | 'auth'
  | 'rate_limited'
  | 'quota'
  | 'persist_failed'
  | 'interrupted'
  | 'navigation_timeout'
  | 'not_granted'
  | 'network'
  | 'cancelled'
  | 'page_changed'
  | 'refused'

export interface CardView {
  planId: string
  tool: string
  page: string
  reason: string
  elements: Array<{ target: string; label: string; value: string | null }>
  // L3 page step (payment, account deletion, password change): the confirm needs the fixed
  // code the server accepts (UI_L3_CODE, "000000"). `error` is set after a wrong code.
  verify?: boolean
  error?: string
}

export type Rating = 'up' | 'down'
// Fixed codes (the server rejects anything else); the panel shows a label for each.
export const FEEDBACK_REASONS = ['wrong_action', 'stopped_early', 'wrong_answer', 'language', 'slow', 'other'] as const
export type FeedbackReason = (typeof FEEDBACK_REASONS)[number]
export const FEEDBACK_NOTE_MAX = 300

export interface Turn {
  role: 'user' | 'assistant' | 'step' | 'system'
  text: string
  citations?: Array<{ title: string; source: string }>
  // The answer of one loop (assistant / system turns): what feedback refers to.
  turnId?: string
  outcome?: string
  origin?: string
  feedback?: Rating
}

export interface Quota {
  limit: number
  used: number
  resets_at: string
}

export interface PanelState {
  auth: { kind: 'none' } | { kind: 'account'; username: string } | { kind: 'guest' }
  connected: boolean            // backend origin permission granted
  build?: string                // the running service worker's build (absent from old workers)
  busy: boolean
  turns: Turn[]
  card: CardView | null
  handoff: { reason: 'challenge' | 'sensitive_field'; detail: string } | null
  grant: { origin: string } | null
  quota: Quota | null
  error: string | null
  history: Turn[] | null
  backend: string
  // The panel's active tab, as THIS account sees it (computed by the service worker).
  site: SiteStatus | null
}

export interface SiteStatus {
  origin: string
  granted: boolean // Chrome permission AND in this account's own allow list
  denied: boolean // a site category WebAgent never works on
  readText: boolean // page text may be sent for this site (per-site switch, default on)
}
