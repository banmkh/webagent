// DOM-agent loop: snapshot -> /v1/chat -> run the one planned UI step -> repeat. Framework-free;
// depends only on the two DOM modules and a minimal chat client so an extension content script
// can reuse it. It NEVER confirms on the user's behalf: an L2 step stops the loop at the confirm
// card and resumes only through resumeAfterConfirm().

import { executeUiStep } from './dom-actions'
import { emit } from './telemetry'
import { preimage, takeSnapshot, type ExcludeInput, type Registry } from './dom-snapshot'
import type { AgentResult, ChatOptions, HistoryTurn, HostContext, UiToolResult } from './types'

export interface UiChatClient {
  chat(message: string, hostContext: HostContext, history?: HistoryTurn[], opts?: ChatOptions): Promise<AgentResult>
  confirm(planId: string, hostContext: HostContext, code?: string): Promise<AgentResult>
}

export interface UiLoopContext {
  message: string
  history: HistoryTurn[]
  toolResults: UiToolResult[]
  step: number
  loopId: string
  registry: Registry
  origin: string
  pendingPlan?: { planId: string; frozen: Map<string, string> }
}

export interface UiAgentDeps {
  api: UiChatClient
  hostContext: HostContext
  doc?: Document
  win?: Window & typeof globalThis
  // The widget's own root; `#copilot-host-root` is always excluded as well.
  widgetRoot?: ExcludeInput
  maxSteps?: number
  settleMs?: number
  onStep?: (text: string) => void
}

const HOST_ROOT_SELECTOR = '#copilot-host-root'
const DEFAULT_MAX_STEPS = 8

function newLoopId(): string {
  const c = globalThis.crypto
  if (c?.randomUUID) return c.randomUUID()
  return Array.from({ length: 16 }, () => Math.floor(Math.random() * 16).toString(16)).join('')
}

export function createUiContext(message: string, history: HistoryTurn[]): UiLoopContext {
  return {
    message,
    history,
    toolResults: [],
    step: 0,
    loopId: newLoopId(),
    registry: new Map(),
    origin: '',
  }
}

function roots(deps: UiAgentDeps, doc: Document): Array<Element | null | undefined> {
  const w = deps.widgetRoot
  return [...(Array.isArray(w) ? w : [w]), doc.querySelector(HOST_ROOT_SELECTOR)]
}

function frozenFrom(result: Extract<AgentResult, { status: 'needs_confirmation' | 'needs_verification' }>): Map<string, string> {
  const frozen = new Map<string, string>()
  for (const e of result.plan.ui?.elements ?? []) frozen.set(e.target, preimage(e))
  return frozen
}

async function drive(
  ctx: UiLoopContext,
  deps: UiAgentDeps,
  first?: AgentResult,
): Promise<{ result: AgentResult; ctx: UiLoopContext }> {
  const doc = deps.doc ?? document
  const win = deps.win ?? window
  const maxSteps = deps.maxSteps ?? DEFAULT_MAX_STEPS
  let pending = first

  for (;;) {
    let result = pending
    pending = undefined

    if (!result) {
      if (ctx.step >= maxSteps) {
        return { result: { status: 'done', answer: `Stopped after ${maxSteps} steps (step limit).` }, ctx }
      }
      const snap = takeSnapshot(doc, { exclude: roots(deps, doc) })
      ctx = { ...ctx, registry: snap.registry, origin: snap.payload.origin, pendingPlan: undefined }
      result = await deps.api.chat(ctx.message, deps.hostContext, ctx.history, {
        dom_snapshot: snap.payload,
        tool_results: ctx.toolResults,
        correlationId: `ui-${ctx.loopId}-s${ctx.step}`,
      })
    }

    // L2 card, or an L3 page step (needs_verification: the user types the fixed code 000000).
    if ((result.status === 'needs_confirmation' || result.status === 'needs_verification') && result.plan.ui) {
      return { result, ctx: { ...ctx, pendingPlan: { planId: result.plan.plan_id, frozen: frozenFrom(result) } } }
    }
    if (result.status !== 'execute' || !result.tool_name.startsWith('ui_')) {
      return { result, ctx: { ...ctx, pendingPlan: undefined } }
    }

    const frozen = ctx.pendingPlan?.planId === result.plan_id ? ctx.pendingPlan.frozen : undefined
    const out = await executeUiStep(result.tool_name, result.args, ctx.registry, {
      doc,
      win,
      widgetRoot: roots(deps, doc),
      expectedOrigin: ctx.origin,
      frozen,
      settleMs: deps.settleMs,
    })
    emit('ui_step', { tool: result.tool_name, ok: out.ok, abort: out.abort ?? '', outcome: out.abort ? '' : out.outcome, step: ctx.step + 1, path: win.location.pathname + win.location.hash })
    if (out.abort) {
      return { result: { status: 'refused', refusal_code: `ui_${out.abort}` }, ctx: { ...ctx, pendingPlan: undefined } }
    }
    deps.onStep?.(out.outcome)
    ctx = {
      ...ctx,
      pendingPlan: undefined,
      step: ctx.step + 1,
      toolResults: [
        ...ctx.toolResults,
        {
          plan_id: result.plan_id,
          tool_name: result.tool_name,
          args: {},
          ok: out.ok,
          output: { outcome: out.outcome, url: win.location.pathname + win.location.hash },
        },
      ],
    }
  }
}

export function runUiLoop(ctx: UiLoopContext, deps: UiAgentDeps): Promise<{ result: AgentResult; ctx: UiLoopContext }> {
  return drive(ctx, deps)
}

// Continues the loop with the server's answer to the user's explicit Confirm click (the caller
// already called api.confirm). The confirmed step runs against the registry from the snapshot
// the card was built from and must still match the plan's frozen preimages.
export function resumeAfterConfirm(
  ctx: UiLoopContext,
  confirmResult: AgentResult,
  deps: UiAgentDeps,
): Promise<{ result: AgentResult; ctx: UiLoopContext }> {
  return drive(ctx, deps, confirmResult)
}
