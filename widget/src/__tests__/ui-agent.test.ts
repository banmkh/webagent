import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createUiContext, resumeAfterConfirm, runUiLoop, type UiAgentDeps, type UiChatClient } from '../ui-agent'
import type { AgentResult, HostContext } from '../types'
import contract from '../../../tests/fixtures/tool_result_contract.json'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'http://x/' }
const exec = (n: number, tool = 'ui_click'): AgentResult => ({ status: 'execute', tool_name: tool, args: { target: 'e1' }, plan_id: `p${n}` })

function fakeApi(results: AgentResult[]) {
  const chat = vi.fn(async (..._args: Parameters<UiChatClient['chat']>) => results.shift() ?? ({ status: 'answered', answer: 'end' } as AgentResult))
  const confirm = vi.fn(async () => ({ status: 'answered', answer: 'x' }) as AgentResult)
  return { chat, confirm } satisfies UiChatClient
}

function deps(api: UiChatClient, extra: Partial<UiAgentDeps> = {}): UiAgentDeps {
  return { api, hostContext, settleMs: 0, ...extra }
}

beforeEach(() => {
  document.body.innerHTML = '<button type="button" id="b">Add</button><div id="copilot-host-root"><button>Widget</button></div>'
})

describe('runUiLoop', () => {
  it('execute->execute->done sends growing tool_results and fresh snapshot', async () => {
    const api = fakeApi([exec(1), exec(2), { status: 'done', answer: 'ok' }])
    const clicks = vi.fn()
    document.getElementById('b')!.addEventListener('click', clicks)
    const onStep = vi.fn()
    const { result } = await runUiLoop(createUiContext('add it', []), deps(api, { onStep }))
    expect(result).toEqual({ status: 'done', answer: 'ok' })
    expect(api.chat).toHaveBeenCalledTimes(3)
    const opts = api.chat.mock.calls.map((c) => c[3] as { dom_snapshot: { elements: unknown[] }; tool_results: unknown[] })
    expect(opts.map((o) => o.tool_results.length)).toEqual([0, 1, 2])
    // widget root is excluded by default
    expect(opts[0].dom_snapshot.elements).toHaveLength(1)
    expect(opts[1].tool_results[0]).toMatchObject({ plan_id: 'p1', tool_name: 'ui_click', args: {}, ok: true, output: { outcome: 'clicked "Add"' } })
    expect(clicks).toHaveBeenCalledTimes(2)
    expect(onStep).toHaveBeenCalledTimes(2)
  })

  it('correlation ids ui-<id>-s0..', async () => {
    const api = fakeApi([exec(1), exec(2), { status: 'done', answer: 'ok' }])
    const ctx = createUiContext('m', [])
    await runUiLoop(ctx, deps(api))
    const ids = api.chat.mock.calls.map((c) => (c[3] as { correlationId: string }).correlationId)
    expect(ids).toEqual([`ui-${ctx.loopId}-s0`, `ui-${ctx.loopId}-s1`, `ui-${ctx.loopId}-s2`])
    expect(ctx.loopId).toMatch(/^[0-9a-f-]+$/)
  })

  it('stops at 8 steps', async () => {
    const api = fakeApi(Array.from({ length: 20 }, (_, i) => exec(i)))
    const { result } = await runUiLoop(createUiContext('m', []), deps(api))
    expect(api.chat).toHaveBeenCalledTimes(8)
    expect(result).toEqual({ status: 'done', answer: 'Stopped after 8 steps (step limit).' })
  })

  it('needs_confirmation sets pendingPlan; resumeAfterConfirm executes and continues', async () => {
    const card: AgentResult = {
      status: 'needs_confirmation',
      plan: {
        action_name: 'ui_click', action_args: {}, sensitivity: 'L2', plan_id: 'pc',
        ui: { tool: 'ui_click', page: '/', reason: 'danger', elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Add', href: '', value: null }] },
      },
    }
    const api = fakeApi([card, { status: 'done', answer: 'finished' }])
    const clicks = vi.fn()
    document.getElementById('b')!.addEventListener('click', clicks)
    const first = await runUiLoop(createUiContext('m', []), deps(api))
    expect(first.result.status).toBe('needs_confirmation')
    expect(first.ctx.pendingPlan?.planId).toBe('pc')
    expect(first.ctx.pendingPlan?.frozen.get('e1')).toBe('button|button||Add|')
    expect(clicks).not.toHaveBeenCalled()

    const second = await resumeAfterConfirm(first.ctx, { status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'pc' }, deps(api))
    expect(clicks).toHaveBeenCalledOnce()
    expect(second.result).toEqual({ status: 'done', answer: 'finished' })
    expect(api.chat.mock.calls[1][3]).toMatchObject({ tool_results: [{ plan_id: 'pc' }] })
  })

  it('an L3 page step (needs_verification) also pauses with a frozen pendingPlan', async () => {
    document.body.innerHTML = '<button type="button" id="b">Pay now</button><div id="copilot-host-root"><button>Widget</button></div>'
    const card: AgentResult = {
      status: 'needs_verification',
      plan: {
        action_name: 'ui_click', action_args: {}, sensitivity: '3', plan_id: 'p3', verification_required: true,
        verification_channel: 'ui_fixed_code',
        ui: { tool: 'ui_click', page: '/', reason: 'danger_l3:pay', elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Pay now', href: '', value: null }] },
      },
    }
    const api = fakeApi([card, { status: 'done', answer: 'paid' }])
    const clicks = vi.fn()
    document.getElementById('b')!.addEventListener('click', clicks)
    const first = await runUiLoop(createUiContext('pay', []), deps(api))
    expect(first.result.status).toBe('needs_verification')
    expect(first.ctx.pendingPlan?.planId).toBe('p3')
    expect(first.ctx.pendingPlan?.frozen.get('e1')).toBe('button|button||Pay now|')
    expect(clicks).not.toHaveBeenCalled()
    const second = await resumeAfterConfirm(first.ctx, { status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'p3' }, deps(api))
    expect(clicks).toHaveBeenCalledOnce()
    expect(second.result).toEqual({ status: 'done', answer: 'paid' })
  })

  it('confirmed step is refused when the element no longer matches the frozen preimage', async () => {
    const card: AgentResult = {
      status: 'needs_confirmation',
      plan: { action_name: 'ui_click', action_args: {}, sensitivity: 'L2', plan_id: 'pc', ui: { tool: 'ui_click', page: '/', reason: '', elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Remove', href: '' }] } },
    }
    const api = fakeApi([card])
    const first = await runUiLoop(createUiContext('m', []), deps(api))
    const out = await resumeAfterConfirm(first.ctx, { status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'pc' }, deps(api))
    expect(out.result).toEqual({ status: 'refused', refusal_code: 'ui_page_changed' })
  })

  it('non-ui execute is terminal', async () => {
    const api = fakeApi([{ status: 'execute', tool_name: 'add_to_cart', args: {}, plan_id: 'h' }])
    const { result } = await runUiLoop(createUiContext('m', []), deps(api))
    expect(result.status).toBe('execute')
    expect(api.chat).toHaveBeenCalledOnce()
  })

  it('abort returns refused without further calls', async () => {
    const api = fakeApi([{ status: 'execute', tool_name: 'ui_click', args: { target: 'e7' }, plan_id: 'p' }, { status: 'done', answer: 'no' }])
    const { result } = await runUiLoop(createUiContext('m', []), deps(api))
    expect(result).toEqual({ status: 'refused', refusal_code: 'ui_invalid' })
    expect(api.chat).toHaveBeenCalledOnce()
  })

  it('never calls api.confirm by itself', async () => {
    const card: AgentResult = {
      status: 'needs_confirmation',
      plan: { action_name: 'ui_click', action_args: {}, sensitivity: 'L2', plan_id: 'pc', ui: { tool: 'ui_click', page: '/', reason: '', elements: [] } },
    }
    const api = fakeApi([card])
    const first = await runUiLoop(createUiContext('m', []), deps(api))
    await resumeAfterConfirm(first.ctx, { status: 'done', answer: 'x' }, deps(api))
    expect(api.confirm).not.toHaveBeenCalled()
  })
})

describe('shared tool_result contract', () => {
  it('widget tool_result shape matches tool_result_contract.json', async () => {
    const api = fakeApi([exec(1), { status: 'done', answer: 'ok' }])
    await runUiLoop(createUiContext('add it', []), deps(api))
    const tr = (api.chat.mock.calls[1][3] as unknown as { tool_results: Array<Record<string, unknown>> }).tool_results[0]
    expect(Object.keys(tr).sort()).toEqual(contract.keys)
    expect(Object.keys(tr.output as object).sort()).toEqual(contract.output_keys)
    expect(tr.args).toEqual({})
    expect(String(tr.tool_name)).toMatch(new RegExp(contract.tool_name_pattern))
  })
})
