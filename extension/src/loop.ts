// The extension's agent loop (plan rev 2 §3.5), split into ports and adapters:
//   nextAction(state, event) → { state, cmd }   pure transition function (unit-tested exhaustively)
//   run(state, event, driver)                    interprets commands through an injected Driver
//
// IDLE ─start→ PRECHECK ─denied→ STOPPED origin_denied (0 fetch) │ ─ungranted→ STOPPED not_granted
//  → SNAPSHOT ─challenge→ PAUSE handoff(challenge) ─resume→ SNAPSHOT (+user_handoff result)
//  → CHAT ─execute ui_*→ EXEC → SETTLE ─same doc→ SNAPSHOT(k+1)
//                                   └navigated→ AWAIT_LOAD ─same origin→ SNAPSHOT │ other → STOPPED origin_left
//  CHAT → needs_confirmation → CARD ─confirm→ CONFIRMING → EXEC(frozen)
//  CHAT → needs_verification (L3 page step) → CARD(verify) ─confirm+code→ CONFIRMING → EXEC(frozen)
//                                                       └wrong code→ CARD(verify, error)
//  CHAT → refused ui_sensitive_field → PAUSE handoff(sensitive_field); anything else terminal → END
//  k == maxSteps → STOPPED step_limit; 2 × no effect → STOPPED no_effect; errors → STOPPED <reason>
//
// The state is persisted after EVERY transition (chrome.storage.session, `loop:<tabId>`) and never
// holds a fill value: the in-flight step's args are dropped and card values are blanked on save.
// It never confirms on the user's behalf — CARD waits for the panel's explicit `confirm`.
import { preimage } from '../../widget/src/dom-snapshot'
import type { DomSnapshot } from '../../widget/src/dom-snapshot'
import type { AgentResult, ChatBody, HistoryTurn, ToolResult } from './api'
import { EMPTY_HOST_CONTEXT } from './api'
import type { CardView, ChallengeInfo, Effect, StopReason } from './protocol'

export const MAX_STEPS = 8

export type Phase =
  | 'IDLE' | 'PRECHECK' | 'SNAPSHOT' | 'CHAT' | 'EXEC' | 'SETTLE' | 'AWAIT_LOAD'
  | 'CARD' | 'CONFIRMING' | 'PAUSE' | 'END' | 'STOPPED'

export const RESTING: Phase[] = ['IDLE', 'CARD', 'PAUSE', 'END', 'STOPPED']

export interface Step {
  tool: string
  args: Record<string, unknown>
  planId: string
  frozen?: Array<[string, string]>
  notes?: Notes
}

export interface Notes {
  found?: string
  explore?: true
}

export interface LoopState {
  loopId: string
  nonce: string
  tabId: number
  phase: Phase
  k: number
  message: string
  history: HistoryTurn[]
  toolResults: ToolResult[]
  origin: string
  noEffect: number
  stale?: number // planned steps in a row whose element had changed before they ran
  step?: Step
  card?: CardView & { frozen: Array<[string, string]>; notes?: Notes }
  handoff?: { reason: 'challenge' | 'sensitive_field'; detail: string }
  result?: AgentResult
  stop?: StopReason
  lastUrl?: string
  lastOutcome?: string
}

export type LoopEvent =
  | { type: 'start'; message: string; history: HistoryTurn[]; tabId: number; origin: string; loopId: string; nonce: string }
  | { type: 'precheck'; denied: boolean; granted: boolean }
  | { type: 'snapshot'; payload: DomSnapshot; challenge: ChallengeInfo | null }
  | { type: 'chat_result'; result: AgentResult }
  | { type: 'exec_done'; ok: boolean; outcome: string; abort?: string }
  | { type: 'settled'; effect: Effect; url: string }
  | { type: 'navigated'; url: string }
  | { type: 'loaded'; origin: string; url: string }
  | { type: 'load_timeout' }
  | { type: 'confirm'; code?: string }
  | { type: 'cancel' }
  | { type: 'resume' }
  | { type: 'stop' }
  | { type: 'error'; reason: StopReason; detail?: string }

export type Cmd =
  | { do: 'precheck'; origin: string }
  | { do: 'snapshot'; query: string }
  | { do: 'chat'; body: ChatBody; cid: string }
  | { do: 'exec'; step: Step }
  | { do: 'settle'; hint: Effect }
  | { do: 'await_load' }
  | { do: 'confirm'; planId: string; cid: string; code?: string }
  | { do: 'none' }

export interface Transition {
  state: LoopState
  cmd: Cmd
}

const STALE_MAX = 2

const NONE: Cmd = { do: 'none' }

function cid(s: LoopState): string {
  return `ext-${s.loopId}-s${s.k}`
}

function path(url: string): string {
  try {
    const u = new URL(url)
    return u.pathname + u.hash
  } catch {
    return ''
  }
}

function stopped(s: LoopState, stop: StopReason, result?: AgentResult): Transition {
  return { state: { ...s, phase: 'STOPPED', stop, step: undefined, result: result ?? s.result }, cmd: NONE }
}

function chatCmd(s: LoopState, snapshot: DomSnapshot): Cmd {
  return {
    do: 'chat',
    cid: cid(s),
    body: { message: s.message, history: s.history, dom_snapshot: snapshot, tool_results: s.toolResults, host_context: EMPTY_HOST_CONTEXT },
  }
}

function frozenFrom(result: AgentResult): Array<[string, string]> {
  const ui = ((result.plan as Record<string, unknown> | undefined)?.ui ?? {}) as { elements?: Array<Record<string, string>> }
  return (ui.elements ?? []).map((e) => [
    e.target,
    preimage({ tag: e.tag ?? '', type: e.type ?? '', role: e.role ?? '', label: e.label ?? '', href: e.href ?? '' }),
  ])
}

function cardFrom(result: AgentResult): CardView & { frozen: Array<[string, string]>; notes?: Notes } {
  const plan = (result.plan ?? {}) as Record<string, unknown>
  const ui = (plan.ui ?? {}) as { tool?: string; page?: string; reason?: string; elements?: Array<Record<string, unknown>> }
  return {
    planId: String(plan.plan_id ?? ''),
    tool: String(ui.tool ?? plan.action_name ?? ''),
    page: String(ui.page ?? ''),
    reason: String(ui.reason ?? ''),
    elements: (ui.elements ?? []).map((e) => ({
      target: String(e.target ?? ''),
      label: String(e.label ?? ''),
      value: typeof e.value === 'string' ? e.value : null,
    })),
    frozen: frozenFrom(result),
    notes: notesFrom(result),
    verify: result.status === 'needs_verification' ? true : undefined,
  }
}

const FOUND_MAX = 1000

function notesFrom(result: AgentResult): Notes {
  const { found, explore } = result as { found?: unknown; explore?: unknown }
  return {
    ...(typeof found === 'string' && found ? { found: found.slice(0, FOUND_MAX) } : {}),
    ...(explore === true ? { explore: true as const } : {}),
  }
}

function onResult(s: LoopState, result: AgentResult): Transition {
  const status = result.status
  // The server found nothing in the text this snapshot sent: read the SAME page once more, picking
  // its text with the server's keywords (in the page's language). Read-only, no DOM action; it is
  // one step of the cap and the server allows it once per request (nodes/answer_plan.reread_state).
  const query = (result as { query?: unknown }).query
  if (status === 'reread' && typeof query === 'string' && query.trim()) {
    const q = query.trim().slice(0, 120)
    return {
      state: {
        ...s,
        phase: 'SNAPSHOT',
        k: s.k + 1,
        result: undefined,
        toolResults: [
          ...s.toolResults,
          { plan_id: '', tool_name: 'page_reread', args: {}, ok: true, output: { outcome: `read the page again for "${q}"`, url: path(s.lastUrl ?? ''), ...notesFrom(result) } },
        ],
      },
      cmd: { do: 'snapshot', query: `${s.message} ${q}` },
    }
  }
  if (status === 'execute' && typeof result.tool_name === 'string' && result.tool_name.startsWith('ui_')) {
    const step: Step = {
      tool: result.tool_name,
      args: (result.args ?? {}) as Record<string, unknown>,
      planId: String(result.plan_id ?? ''),
      frozen: s.card && s.card.planId === result.plan_id ? s.card.frozen : undefined,
      notes: s.card && s.card.planId === result.plan_id ? s.card.notes : notesFrom(result),
    }
    return { state: { ...s, phase: 'EXEC', step, card: undefined, result: undefined }, cmd: { do: 'exec', step } }
  }
  if ((status === 'needs_confirmation' || status === 'needs_verification') && (result.plan as Record<string, unknown> | undefined)?.ui) {
    return { state: { ...s, phase: 'CARD', card: cardFrom(result), result }, cmd: NONE }
  }
  // A wrong L3 code leaves the plan pending server-side (below the attempt cap): keep the card live.
  if (s.phase === 'CONFIRMING' && s.card?.verify && status === 'blocked' && result.refusal_code === 'verification_failed') {
    return { state: { ...s, phase: 'CARD', card: { ...s.card, error: 'Wrong code. Type 000000 to confirm.' } }, cmd: NONE }
  }
  if (status === 'refused' && result.refusal_code === 'ui_sensitive_field') {
    return {
      state: { ...s, phase: 'PAUSE', handoff: { reason: 'sensitive_field', detail: 'This field needs you (password, card or code).' }, result },
      cmd: NONE,
    }
  }
  return { state: { ...s, phase: 'END', card: undefined, step: undefined, result, stop: 'done' }, cmd: NONE }
}

export function initialState(tabId = -1): LoopState {
  return { loopId: '', nonce: '', tabId, phase: 'IDLE', k: 0, message: '', history: [], toolResults: [], origin: '', noEffect: 0 }
}

export function nextAction(s: LoopState, e: LoopEvent, maxSteps = MAX_STEPS): Transition {
  if (e.type === 'error') return stopped(s, e.reason)
  if (e.type === 'stop') return stopped(s, 'cancelled')

  switch (s.phase) {
    case 'IDLE':
    case 'END':
    case 'STOPPED':
      if (e.type !== 'start') return { state: s, cmd: NONE }
      return {
        state: {
          ...initialState(e.tabId), loopId: e.loopId, nonce: e.nonce, message: e.message, history: e.history,
          origin: e.origin, phase: 'PRECHECK',
        },
        cmd: { do: 'precheck', origin: e.origin },
      }

    case 'PRECHECK':
      if (e.type !== 'precheck') return { state: s, cmd: NONE }
      if (e.denied) return stopped(s, 'origin_denied')
      if (!e.granted) return stopped(s, 'not_granted')
      return { state: { ...s, phase: 'SNAPSHOT' }, cmd: { do: 'snapshot', query: s.message } }

    case 'SNAPSHOT':
      if (e.type !== 'snapshot') return { state: s, cmd: NONE }
      if (e.challenge) {
        return { state: { ...s, phase: 'PAUSE', handoff: { reason: 'challenge', detail: e.challenge.detail } }, cmd: NONE }
      }
      if (e.payload.origin !== s.origin) return stopped(s, 'origin_left')
      if (s.k >= maxSteps) {
        return stopped(s, 'step_limit', { status: 'done', answer: `Stopped after ${maxSteps} steps (step limit).` })
      }
      return { state: { ...s, phase: 'CHAT', lastUrl: e.payload.url }, cmd: chatCmd(s, e.payload) }

    case 'CHAT':
    case 'CONFIRMING':
      if (e.type !== 'chat_result') return { state: s, cmd: NONE }
      return onResult(s, e.result)

    case 'EXEC':
      if (e.type === 'navigated') return { state: { ...s, phase: 'AWAIT_LOAD', lastUrl: e.url }, cmd: { do: 'await_load' } }
      if (e.type !== 'exec_done') return { state: s, cmd: NONE }
      if (!e.ok) {
        // The element is not what the server saw (a counter in its label loaded, a re-render). Nothing
        // was touched: look again and let the server plan afresh, with a new card if it needs one.
        // Twice in a row at most, and it counts toward the step cap.
        const stale = (s.stale ?? 0) + 1
        if (e.abort === 'page_changed' && stale <= STALE_MAX && s.k + 1 < maxSteps) {
          return {
            state: { ...s, phase: 'SNAPSHOT', k: s.k + 1, stale, step: undefined, card: undefined, result: undefined },
            cmd: { do: 'snapshot', query: s.message },
          }
        }
        return stopped(s, e.abort === 'refused_challenge' ? 'refused' : 'page_changed', { status: 'refused', refusal_code: `ui_${e.abort ?? 'invalid'}` })
      }
      return {
        state: { ...s, phase: 'SETTLE', step: s.step ? { ...s.step, args: {} } : undefined, lastOutcome: e.outcome },
        cmd: { do: 'settle', hint: s.step?.tool === 'ui_fill' ? 'value' : 'none' },
      }

    case 'SETTLE': {
      if (e.type === 'navigated') return { state: { ...s, phase: 'AWAIT_LOAD', lastUrl: e.url }, cmd: { do: 'await_load' } }
      if (e.type !== 'settled') return { state: s, cmd: NONE }
      return afterStep(s, e.effect, e.url, maxSteps)
    }

    case 'AWAIT_LOAD':
      if (e.type === 'load_timeout') return stopped(s, 'navigation_timeout')
      if (e.type !== 'loaded') return { state: s, cmd: NONE }
      if (e.origin !== s.origin) return stopped(s, 'origin_left')
      return afterStep(s, 'url', e.url, maxSteps)

    case 'CARD':
      if (e.type === 'cancel') return { state: { ...s, phase: 'END', card: undefined, stop: 'cancelled' }, cmd: NONE }
      if (e.type !== 'confirm' || !s.card) return { state: s, cmd: NONE }
      // The code rides only on the command, never on the persisted state.
      return {
        state: { ...s, phase: 'CONFIRMING', card: { ...s.card, error: undefined } },
        cmd: s.card.verify
          ? { do: 'confirm', planId: s.card.planId, cid: cid(s), code: e.code ?? '' }
          : { do: 'confirm', planId: s.card.planId, cid: cid(s) },
      }

    case 'PAUSE':
      if (e.type === 'cancel') return { state: { ...s, phase: 'END', handoff: undefined, stop: 'cancelled' }, cmd: NONE }
      if (e.type !== 'resume' || !s.handoff) return { state: s, cmd: NONE }
      return {
        state: {
          ...s,
          phase: 'PRECHECK',
          handoff: undefined,
          toolResults: [
            ...s.toolResults,
            {
              plan_id: '',
              tool_name: 'user_handoff',
              args: {},
              ok: true,
              output: { outcome: `the user completed a step themselves (${s.handoff.reason})`, url: path(s.lastUrl ?? '') },
            },
          ],
        },
        cmd: { do: 'precheck', origin: s.origin },
      }
  }
  return { state: s, cmd: NONE }
}

function afterStep(s: LoopState, effect: Effect, url: string, maxSteps: number): Transition {
  const noEffect = effect === 'none' ? s.noEffect + 1 : 0
  const outcome = (s.lastOutcome ?? 'step done') + (effect === 'none' ? ' (no visible change)' : '')
  const toolResults = [
    ...s.toolResults,
    { plan_id: s.step?.planId ?? '', tool_name: s.step?.tool ?? '', args: {}, ok: true, output: { outcome, url: path(url), ...s.step?.notes } },
  ]
  const next: LoopState = { ...s, k: s.k + 1, noEffect, stale: 0, toolResults, step: undefined, lastUrl: url, lastOutcome: undefined }
  if (noEffect >= 2) return stopped(next, 'no_effect', { status: 'done', answer: 'Stopped: the last two steps changed nothing on the page.' })
  if (next.k >= maxSteps) {
    return stopped(next, 'step_limit', { status: 'done', answer: `Stopped after ${maxSteps} steps (step limit).` })
  }
  return { state: { ...next, phase: 'SNAPSHOT' }, cmd: { do: 'snapshot', query: next.message } }
}

// What may be written to storage: no fill values (in-flight args dropped, card values blanked).
export function persistable(s: LoopState): LoopState {
  const out: LoopState = { ...s }
  if (out.step) out.step = { ...out.step, args: {} }
  if (out.card) out.card = { ...out.card, elements: out.card.elements.map((e) => ({ ...e, value: null })) }
  if (out.result) {
    const r = { ...out.result } as Record<string, unknown>
    delete r.args
    if (r.plan && typeof r.plan === 'object') {
      const plan = { ...(r.plan as Record<string, unknown>) }
      delete plan.action_args
      if (plan.ui && typeof plan.ui === 'object') {
        const ui = { ...(plan.ui as Record<string, unknown>) }
        ui.elements = ((ui.elements as Array<Record<string, unknown>>) ?? []).map((e) => ({ ...e, value: null }))
        plan.ui = ui
      }
      r.plan = plan
    }
    out.result = r as AgentResult
  }
  return out
}

// After a service-worker restart: resting phases resume as they were; a phase that was mid-step
// (a call or a DOM action in flight) is reported as interrupted — nothing is re-sent or re-executed.
export function recover(s: LoopState): LoopState {
  if (RESTING.includes(s.phase)) return s
  if (s.phase === 'SNAPSHOT' || s.phase === 'PRECHECK') return s
  return { ...s, phase: 'STOPPED', stop: 'interrupted', step: undefined }
}

// ── Driver (adapters) ─────────────────────────────────────────────────────────

export interface Driver {
  precheck(origin: string): Promise<{ denied: boolean; granted: boolean }>
  snapshot(query: string): Promise<{ payload: DomSnapshot; challenge: ChallengeInfo | null }>
  exec(step: Step): Promise<{ ok: boolean; outcome: string; abort?: string } | { navigated: string }>
  settle(hint: Effect): Promise<{ effect: Effect; url: string } | { navigated: string }>
  awaitLoad(): Promise<{ origin: string; url: string } | null>
  chat(body: ChatBody, cid: string): Promise<AgentResult>
  confirm(planId: string, cid: string, code?: string): Promise<AgentResult>
  persist(s: LoopState): Promise<void>
  emit(s: LoopState): void
  errorReason(err: unknown): StopReason
}

async function perform(cmd: Cmd, d: Driver): Promise<LoopEvent | null> {
  try {
    switch (cmd.do) {
      case 'none':
        return null
      case 'precheck': {
        const r = await d.precheck(cmd.origin)
        return { type: 'precheck', ...r }
      }
      case 'snapshot': {
        const r = await d.snapshot(cmd.query)
        return { type: 'snapshot', ...r }
      }
      case 'chat':
        return { type: 'chat_result', result: await d.chat(cmd.body, cmd.cid) }
      case 'confirm':
        return { type: 'chat_result', result: await d.confirm(cmd.planId, cmd.cid, cmd.code) }
      case 'exec': {
        const r = await d.exec(cmd.step)
        return 'navigated' in r ? { type: 'navigated', url: r.navigated } : { type: 'exec_done', ...r }
      }
      case 'settle': {
        const r = await d.settle(cmd.hint)
        return 'navigated' in r ? { type: 'navigated', url: r.navigated } : { type: 'settled', ...r }
      }
      case 'await_load': {
        const r = await d.awaitLoad()
        return r ? { type: 'loaded', ...r } : { type: 'load_timeout' }
      }
    }
  } catch (err) {
    return { type: 'error', reason: d.errorReason(err) }
  }
  return null
}

// Feed one event and keep going until the loop rests (CARD / PAUSE / END / STOPPED / IDLE).
export async function run(state: LoopState, event: LoopEvent, d: Driver, maxSteps = MAX_STEPS): Promise<LoopState> {
  let s = state
  let ev: LoopEvent | null = event
  while (ev) {
    const t = nextAction(s, ev, maxSteps)
    s = t.state
    try {
      await d.persist(persistable(s))
    } catch {
      s = { ...s, phase: 'STOPPED', stop: 'persist_failed', step: undefined }
      d.emit(s)
      return s
    }
    d.emit(s)
    ev = await perform(t.cmd, d)
  }
  return s
}
