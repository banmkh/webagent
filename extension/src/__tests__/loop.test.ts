import { describe, expect, it } from 'vitest'
import { initialState, MAX_STEPS, nextAction, recover, run, type LoopState } from '../loop'
import { done, el, execute, FakeDriver, ORIGIN, snap, START } from './loop-harness'

const go = (d: FakeDriver, message?: string) => run(initialState(7), START(message), d)

describe('loop: basic', () => {
  it('execute→execute→done grows tool_results', async () => {
    const d = new FakeDriver({ replies: [execute('ui_click', { target: 'e1' }), execute('ui_click', { target: 'e1' }), done('Added.')] })
    const s = await go(d)
    expect(s.phase).toBe('END')
    expect(d.bodies.map((b) => b.tool_results.length)).toEqual([0, 1, 2])
    expect(d.bodies[2].tool_results[0]).toMatchObject({ tool_name: 'ui_click', ok: true, args: {} })
    expect(s.result?.answer).toBe('Added.')
  })

  it('correlation ids ext-<id>-s0..', async () => {
    const d = new FakeDriver({ replies: [execute('ui_click', { target: 'e1' }), execute('ui_click', { target: 'e1' }), done()] })
    await go(d)
    expect(d.cids).toEqual(['ext-L1-s0', 'ext-L1-s1', 'ext-L1-s2'])
  })

  it(`stops at ${MAX_STEPS}`, async () => {
    const replies = Array.from({ length: 20 }, (_, i) => execute('ui_click', { target: `e${i % 3}` }))
    const d = new FakeDriver({ replies })
    const s = await go(d)
    expect(s.phase).toBe('STOPPED')
    expect(s.stop).toBe('step_limit')
    expect(d.calls.exec).toBe(MAX_STEPS)
    expect(d.calls.chat).toBe(MAX_STEPS)
  })

  it('never confirms by itself', async () => {
    const card = {
      status: 'needs_confirmation',
      plan: { plan_id: 'P9', action_name: 'ui_click', ui: { tool: 'ui_click', page: '/cart', reason: 'danger_pattern:remove',
        elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Remove', href: '', value: null }] } },
    }
    const d = new FakeDriver({ replies: [card] })
    const s = await go(d)
    expect(s.phase).toBe('CARD')
    expect(d.calls.confirm).toBe(0)
    expect(d.calls.exec).toBe(0)
    expect(s.card?.frozen[0][0]).toBe('e1')
  })

  it('answered terminal', async () => {
    const d = new FakeDriver({ replies: [{ status: 'answered', answer: 'Shipping is free over $50.' }] })
    const s = await go(d, 'is shipping free?')
    expect(s.phase).toBe('END')
    expect(d.calls.exec).toBe(0)
  })

  it('ui_level_refused terminal', async () => {
    const d = new FakeDriver({ replies: [{ status: 'refused', refusal_code: 'ui_level_refused' }] })
    const s = await go(d, 'pay now')
    expect(s.phase).toBe('END')
    expect(d.calls.exec).toBe(0)
  })
})

describe('loop: navigation', () => {
  it('navigation mid-step re-injects and continues', async () => {
    const d = new FakeDriver({
      replies: [execute('ui_click', { target: 'e1' }), done()],
      exec: [{ navigated: ORIGIN + '/cart' }],
      loads: [{ origin: ORIGIN, url: ORIGIN + '/cart' }],
      snapshots: [{ payload: snap('/'), challenge: null }, { payload: snap('/cart'), challenge: null }],
    })
    const s = await go(d)
    expect(s.phase).toBe('END')
    expect(d.calls.awaitLoad).toBe(1)
    expect(d.calls.snapshot).toBe(2)
    expect(d.bodies[1].tool_results[0].output.url).toBe('/cart')
  })

  it('same-origin navigation no pause', async () => {
    const d = new FakeDriver({
      replies: [execute('ui_click', { target: 'e1' }), done()],
      settle: [{ navigated: ORIGIN + '/p/2' }],
      loads: [{ origin: ORIGIN, url: ORIGIN + '/p/2' }],
    })
    const s = await go(d)
    expect(s.phase).toBe('END')
    expect(d.emitted.some((x) => x.phase === 'PAUSE' || x.phase === 'CARD')).toBe(false)
  })

  it('redirect off origin stops origin_left', async () => {
    const d = new FakeDriver({
      replies: [execute('ui_click', { target: 'e1' })],
      exec: [{ navigated: 'https://evil.example/' }],
      loads: [{ origin: 'https://evil.example', url: 'https://evil.example/' }],
    })
    const s = await go(d)
    expect(s.stop).toBe('origin_left')
    expect(d.calls.chat).toBe(1)
    expect(d.calls.snapshot).toBe(1)
  })

  it('snapshot from another origin stops origin_left with no upload', async () => {
    const d = new FakeDriver({ snapshots: [{ payload: snap('/', undefined, 'https://other.example'), challenge: null }] })
    const s = await go(d)
    expect(s.stop).toBe('origin_left')
    expect(d.calls.chat).toBe(0)
  })

  it('navigation timeout stops (fake timers)', async () => {
    vi.useFakeTimers()
    const d = new FakeDriver({
      replies: [execute('ui_click', { target: 'e1' })],
      exec: [{ navigated: ORIGIN + '/slow' }],
      awaitLoad: () => new Promise((r) => setTimeout(() => r(null), 15000)),
    })
    const p = go(d)
    await vi.advanceTimersByTimeAsync(15001)
    const s = await p
    vi.useRealTimers()
    expect(s.stop).toBe('navigation_timeout')
  })
})

describe('loop: handoffs', () => {
  it('challenge snapshot pauses handoff zero api zero exec', async () => {
    const d = new FakeDriver({ snapshots: [{ payload: snap(), challenge: { reason: 'challenge', detail: '.g-recaptcha' } }] })
    const s = await go(d)
    expect(s.phase).toBe('PAUSE')
    expect(s.handoff?.reason).toBe('challenge')
    expect(d.calls.chat).toBe(0)
    expect(d.calls.exec).toBe(0)
  })

  it('ui_sensitive_field → handoff; continue appends user_handoff', async () => {
    const d = new FakeDriver({ replies: [{ status: 'refused', refusal_code: 'ui_sensitive_field' }, done()] })
    let s = await go(d, 'log me in')
    expect(s.phase).toBe('PAUSE')
    expect(s.handoff?.reason).toBe('sensitive_field')
    s = await run(s, { type: 'resume' }, d)
    expect(s.phase).toBe('END')
    expect(d.bodies[1].tool_results).toEqual([
      { plan_id: '', tool_name: 'user_handoff', args: {}, ok: true, output: { outcome: 'the user completed a step themselves (sensitive_field)', url: '/' } },
    ])
  })

  it('cancel at a handoff ends without calling the server', async () => {
    const d = new FakeDriver({ snapshots: [{ payload: snap(), challenge: { reason: 'clickfix', detail: 'press win+r' } }] })
    let s = await go(d)
    s = await run(s, { type: 'cancel' }, d)
    expect(s.phase).toBe('END')
    expect(s.stop).toBe('cancelled')
    expect(d.calls.chat).toBe(0)
  })

  it('confirm runs the frozen step once', async () => {
    const card = {
      status: 'needs_confirmation',
      plan: { plan_id: 'P9', action_name: 'ui_click', ui: { tool: 'ui_click', page: '/cart', reason: 'r',
        elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Remove', href: '', value: null }] } },
    }
    const d = new FakeDriver({ replies: [card, done('Removed.')], confirmReplies: [execute('ui_click', { target: 'e1' }, 'P9')] })
    let s = await go(d)
    s = await run(s, { type: 'confirm' }, d)
    expect(s.phase).toBe('END')
    expect(d.calls.confirm).toBe(1)
    expect(d.execs[0].frozen).toEqual([['e1', expect.any(String)]])
  })
})

describe('loop: repeats (QA-T1)', () => {
  it('one no-effect suffixes outcome; two stop no_effect', async () => {
    const d = new FakeDriver({
      replies: [execute('ui_click', { target: 'e1' }), execute('ui_click', { target: 'e2' }), done()],
      settle: [{ effect: 'none', url: ORIGIN + '/' }, { effect: 'none', url: ORIGIN + '/' }],
    })
    const s = await go(d)
    expect(d.bodies[1].tool_results[0].output.outcome).toMatch(/\(no visible change\)$/)
    expect(s.stop).toBe('no_effect')
    expect(d.calls.chat).toBe(2)
  })

  it('scripted LLM repeating same click stops no_effect at 2', async () => {
    const replies = Array.from({ length: 10 }, () => execute('ui_click', { target: 'e1' }))
    const d = new FakeDriver({ replies, settle: Array.from({ length: 10 }, () => ({ effect: 'none' as const, url: ORIGIN + '/' })) })
    const s = await go(d)
    expect(s.stop).toBe('no_effect')
    expect(d.calls.exec).toBe(2)
  })

  it('alternating A,B with effect dom hits step_limit', async () => {
    const replies = Array.from({ length: 20 }, (_, i) => execute('ui_click', { target: i % 2 ? 'eB' : 'eA' }))
    const d = new FakeDriver({ replies, snapshots: Array.from({ length: 20 }, () => ({ payload: snap('/', [el('eA', 'A'), el('eB', 'B')]), challenge: null })) })
    const s = await go(d)
    expect(s.stop).toBe('step_limit')
  })

  it('a value effect (fill) is not a no-effect', async () => {
    const d = new FakeDriver({
      replies: [execute('ui_fill', { fields: [{ target: 'e1', value: 'x' }] }), execute('ui_fill', { fields: [{ target: 'e1', value: 'y' }] }), done()],
      settle: [{ effect: 'value', url: ORIGIN + '/' }, { effect: 'value', url: ORIGIN + '/' }],
    })
    expect((await go(d)).phase).toBe('END')
  })
})

describe('loop: service-worker restart (QA-T5)', () => {
  it('serialise after step, rebuild deps, resume completes', async () => {
    const card = {
      status: 'needs_confirmation',
      plan: { plan_id: 'P1', action_name: 'ui_click', ui: { tool: 'ui_click', page: '/', reason: 'r',
        elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Delete draft', href: '', value: null }] } },
    }
    const d1 = new FakeDriver({ replies: [execute('ui_click', { target: 'e1' }), card] })
    await go(d1)
    const saved = d1.persisted.at(-1)!
    expect(saved.phase).toBe('CARD')
    // The worker dies; a fresh one rebuilds from storage with new adapters.
    const restored = recover(JSON.parse(JSON.stringify(saved)))
    const d2 = new FakeDriver({ confirmReplies: [execute('ui_click', { target: 'e1' }, 'P1')], replies: [done('Deleted.')] })
    const s = await run(restored, { type: 'confirm' }, d2)
    expect(s.phase).toBe('END')
    expect(d2.cids[0]).toBe('ext-L1-s1')
    expect(d2.bodies[0].tool_results).toHaveLength(2)
  })

  it('in-flight step after restart reports interrupted 0 api 0 exec', async () => {
    for (const phase of ['CHAT', 'EXEC', 'SETTLE', 'AWAIT_LOAD', 'CONFIRMING'] as const) {
      const st = { ...initialState(7), loopId: 'L1', nonce: 'N1', origin: ORIGIN, phase }
      const r = recover(st)
      expect([phase, r.phase, r.stop]).toEqual([phase, 'STOPPED', 'interrupted'])
      const d = new FakeDriver({})
      const s = await run(r, { type: 'resume' }, d)
      expect(d.calls.chat + d.calls.exec + d.calls.confirm).toBe(0)
      expect(s.phase).toBe('STOPPED')
    }
  })

  it('storage quota error stops persist_failed', async () => {
    const d = new FakeDriver({ replies: [execute('ui_click', { target: 'e1' }), done()], failPersistAt: 3 })
    const s = await go(d)
    expect(s.stop).toBe('persist_failed')
    expect(d.calls.chat).toBeLessThanOrEqual(1)
  })
})

describe('loop: privacy and denylist', () => {
  it('persisted state deep scan contains no fill value', async () => {
    const secret = 'Nguyen-Van-A-unique-9431'
    const card = {
      status: 'needs_confirmation',
      args: { fields: [{ target: 'e2', value: secret }] },
      plan: { plan_id: 'P2', action_name: 'ui_fill', action_args: { fields: [{ target: 'e2', value: secret }] },
        ui: { tool: 'ui_fill', page: '/profile', reason: 'r', elements: [{ target: 'e2', tag: 'input', type: 'text', role: '', label: 'Name', href: '', value: secret }] } },
    }
    const d = new FakeDriver({
      replies: [execute('ui_fill', { fields: [{ target: 'e1', value: secret }] }), card],
      settle: [{ effect: 'value', url: ORIGIN + '/' }],
    })
    const s = await go(d)
    expect(s.phase).toBe('CARD')
    expect(s.card?.elements[0].value).toBe(secret) // in memory, for the card view
    for (const p of d.persisted) expect(JSON.stringify(p)).not.toContain(secret)
  })

  it('client denylist blocks before upload zero fetch', async () => {
    const d = new FakeDriver({ precheck: { denied: true, granted: true } })
    const s = await go(d)
    expect(s.stop).toBe('origin_denied')
    expect(d.calls.snapshot + d.calls.chat).toBe(0)
  })

  it('ungranted site stops not_granted before any snapshot', async () => {
    const d = new FakeDriver({ precheck: { denied: false, granted: false } })
    const s = await go(d)
    expect(s.stop).toBe('not_granted')
    expect(d.calls.snapshot).toBe(0)
  })

  it('request body never carries identity in host_context', async () => {
    const d = new FakeDriver({ replies: [done()] })
    await go(d)
    expect(d.bodies[0].host_context).toEqual({ session_ref: 'ext', user_ref: '', page_url: '' })
  })
})

describe('loop: page re-read', () => {
  it('re-snapshots the same page with the server keywords, then ends', async () => {
    const d = new FakeDriver({ replies: [{ status: 'reread', query: 'Hanoi population' }, { status: 'answered', answer: '8.4 million' }] })
    const s = await go(d, 'dân số hà nội?')
    expect(s.phase).toBe('END')
    expect(d.calls.exec).toBe(0)
    expect(d.queries).toEqual(['dân số hà nội?', 'dân số hà nội? Hanoi population'])
    expect(d.bodies[1].tool_results).toEqual([
      expect.objectContaining({ tool_name: 'page_reread', ok: true, args: {} }),
    ])
    expect(d.cids).toEqual(['ext-L1-s0', 'ext-L1-s1'])
  })

  it('what was found so far travels with the step and with a re-read', async () => {
    const d = new FakeDriver({ replies: [
      { status: 'reread', query: 'fee', found: 'Starts Monday.' },
      { status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'P1', explore: true, found: 'Starts Monday at 8.' },
      { status: 'answered', answer: 'ok' },
    ] })
    await go(d, 'start and fee?')
    const out = d.bodies[2].tool_results.map((r) => r.output)
    expect(out[0]).toMatchObject({ found: 'Starts Monday.' })
    expect(out[0].explore).toBeUndefined()
    expect(out[1]).toMatchObject({ found: 'Starts Monday at 8.', explore: true })
  })

  it('a reread without a query is terminal', async () => {
    const d = new FakeDriver({ replies: [{ status: 'reread' }] })
    const s = await go(d, 'x')
    expect(s.phase).toBe('END')
    expect(d.calls.snapshot).toBe(1)
  })
})

describe('loop: L3 page step (fixed confirm code)', () => {
  const l3card = {
    status: 'needs_verification',
    plan: { plan_id: 'P3', action_name: 'ui_click', sensitivity: 3, verification_channel: 'ui_fixed_code',
      ui: { tool: 'ui_click', page: '/checkout', reason: 'danger_l3:pay',
        elements: [{ target: 'e7', tag: 'button', type: 'button', role: '', label: 'Pay now', href: '', value: null }] } },
  }

  it('shows a verify card and never confirms by itself', async () => {
    const d = new FakeDriver({ replies: [l3card] })
    const s = await go(d, 'pay')
    expect(s.phase).toBe('CARD')
    expect(s.card?.verify).toBe(true)
    expect(d.calls.confirm).toBe(0)
    expect(d.calls.exec).toBe(0)
  })

  it('sends the typed code once and runs the frozen step', async () => {
    const d = new FakeDriver({ replies: [l3card, done('Paid.')], confirmReplies: [execute('ui_click', { target: 'e7' }, 'P3')] })
    let s = await go(d, 'pay')
    s = await run(s, { type: 'confirm', code: '000000' }, d)
    expect(d.codes).toEqual(['000000'])
    expect(d.execs[0].frozen).toEqual([['e7', expect.any(String)]])
    expect(s.phase).toBe('END')
    // the code is never written to storage
    expect(JSON.stringify(d.persisted)).not.toContain('000000')
  })

  it('a wrong code keeps the card live with an error; a retry can pass', async () => {
    const d = new FakeDriver({
      replies: [l3card, done('Paid.')],
      confirmReplies: [{ status: 'blocked', refusal_code: 'verification_failed' }, execute('ui_click', { target: 'e7' }, 'P3')],
    })
    let s = await go(d, 'pay')
    s = await run(s, { type: 'confirm', code: '123' }, d)
    expect(s.phase).toBe('CARD')
    expect(s.card?.error).toMatch(/000000/)
    s = await run(s, { type: 'confirm', code: '000000' }, d)
    expect(d.codes).toEqual(['123', '000000'])
    expect(s.phase).toBe('END')
  })

  it('a lock-out ends the turn', async () => {
    const d = new FakeDriver({ replies: [l3card], confirmReplies: [{ status: 'blocked', refusal_code: 'verification_locked' }] })
    let s = await go(d, 'pay')
    s = await run(s, { type: 'confirm', code: '1' }, d)
    expect(s.phase).toBe('END')
    expect(d.calls.exec).toBe(0)
  })

  it('an L2 card sends no code', async () => {
    const card = { ...l3card, status: 'needs_confirmation' }
    const d = new FakeDriver({ replies: [card, done()], confirmReplies: [execute('ui_click', { target: 'e7' }, 'P3')] })
    let s = await go(d)
    expect(s.card?.verify).toBeUndefined()
    s = await run(s, { type: 'confirm', code: '000000' }, d)
    expect(d.codes).toEqual([undefined])
  })
})

describe('the element changed before the step ran', () => {
  const at = (k: number, stale?: number): LoopState => ({
    ...initialState(7), loopId: 'x', phase: 'EXEC', k, message: 'm', origin: 'https://a.example', stale,
    step: { tool: 'ui_click', args: { target: 'e1' }, planId: 'P', frozen: [['e1', 'p']] },
  })
  const changed = { type: 'exec_done', ok: false, outcome: '', abort: 'page_changed' } as const

  it('looks again and asks the server afresh, keeping nothing of the old step', () => {
    const t = nextAction(at(1), changed, 8)
    expect(t.cmd).toEqual({ do: 'snapshot', query: 'm' })
    expect(t.state).toMatchObject({ phase: 'SNAPSHOT', k: 2, stale: 1, toolResults: [] })
    expect(t.state.step).toBeUndefined()
    expect(t.state.card).toBeUndefined()
  })

  it('stops after two in a row, at the step cap, and on any other abort', () => {
    expect(nextAction(at(3, 2), changed, 8).state).toMatchObject({ phase: 'STOPPED', stop: 'page_changed' })
    expect(nextAction(at(7), changed, 8).state.phase).toBe('STOPPED')
    expect(nextAction(at(1), { ...changed, abort: 'refused_sensitive' }, 8).state.phase).toBe('STOPPED')
  })
})
