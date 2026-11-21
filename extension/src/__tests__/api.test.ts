import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { AuthError, createApi, QuotaError, RateLimited } from '../api'
import { initialState, run } from '../loop'
import { done, el, execute, FakeDriver, snap, START } from './loop-harness'

const CHAT_FIXTURE = resolve(__dirname, '../../../tests/fixtures/ext_chat_body_step3.json')
const CONTRACT = resolve(__dirname, '../../../tests/fixtures/tool_result_contract.json')

function recorder(status = 200, body: unknown = { status: 'done', answer: 'ok' }) {
  const calls: Array<{ url: string; init: RequestInit }> = []
  const fetchImpl = (async (url: string, init: RequestInit) => {
    calls.push({ url, init })
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  }) as unknown as typeof fetch
  return { calls, fetchImpl }
}

const api = (r: ReturnType<typeof recorder>, token: string | null = 'wa_pt_abc_def') =>
  createApi({ baseUrl: 'https://agent.example', getToken: async () => token, fetchImpl: r.fetchImpl })

describe('api client', () => {
  it('api sends Bearer no host_context identity', async () => {
    const r = recorder()
    await api(r).chat({ message: 'hi', history: [], tool_results: [], host_context: { session_ref: 'ext', user_ref: '', page_url: '' } }, 'ext-L-s0')
    const h = r.calls[0].init.headers as Record<string, string>
    expect(h.Authorization).toBe('Bearer wa_pt_abc_def')
    expect(h['X-Correlation-ID']).toBe('ext-L-s0')
    const body = JSON.parse(String(r.calls[0].init.body))
    expect(body.host_context).toEqual({ session_ref: 'ext', user_ref: '', page_url: '' })
    expect(JSON.stringify(body)).not.toContain('wa_pt_')
  })

  it('login/register/guest send no Authorization header', async () => {
    const r = recorder(200, { token: 't', token_id: 'i', kind: 'guest', username: null, expires_at: null, quota: { limit: 1, used: 0, resets_at: '' } })
    const a = api(r)
    await a.login('u', 'p')
    await a.register('u', 'p', 'invite')
    await a.guest()
    for (const c of r.calls) expect((c.init.headers as Record<string, string>).Authorization).toBeUndefined()
    expect(r.calls.map((c) => c.url.replace('https://agent.example', ''))).toEqual(['/v1/ext/login', '/v1/ext/register', '/v1/ext/guest'])
  })

  it('api 401 → auth error', async () => {
    await expect(api(recorder(401, { error: { code: 'invalid_token', message: 'x' } })).me()).rejects.toBeInstanceOf(AuthError)
  })

  it('api 429 → rate_limited', async () => {
    await expect(api(recorder(429, { error: { code: 'rate_limited', message: 'slow' } })).me()).rejects.toBeInstanceOf(RateLimited)
  })

  it('api 429 quota_exceeded → quota error (not a rate limit)', async () => {
    const e = await api(recorder(429, { error: { code: 'quota_exceeded', message: 'q' } })).me().catch((x) => x)
    expect(e).toBeInstanceOf(QuotaError)
    expect(e.code).toBe('quota_exceeded')
  })

  it('telemetry failure never throws', async () => {
    await expect(api(recorder(500)).events([{ kind: 'x', ts: 1, data: {} }])).resolves.toBeUndefined()
  })
})

// The exact body the loop sends on its third call — replayed against the real app by
// tests/test_extension_chat.py::test_ts_recorded_chat_body_fixture_replays_against_app.
async function step3Body() {
  const page = [el('e1', 'Add to cart'), el('e2', 'Search', { tag: 'input', type: 'search', name: 'q', in_form: true }),
    el('e3', 'Cart (1)', { tag: 'a', role: 'link', href: '/shop.html#/cart' })]
  const d = new FakeDriver({
    replies: [execute('ui_click', { target: 'e1' }, 'p0'), execute('ui_click', { target: 'e3' }, 'p1'), done()],
    snapshots: [0, 1, 2].map(() => ({ payload: snap('/shop.html', page), challenge: null })),
    settle: [{ effect: 'dom', url: 'https://shop.example/shop.html' }, { effect: 'url', url: 'https://shop.example/shop.html#/cart' }],
  })
  await run(initialState(7), START('add the shirt to my cart and open the cart'), d)
  return { body: d.bodies[2], cid: d.cids[2] }
}

describe('fixtures shared with the Python suite', () => {
  it('writes chat_body_step3.json (and matches the committed copy)', async () => {
    const { body, cid } = await step3Body()
    const rec = { correlation_id: cid, body }
    if (process.env.UPDATE_FIXTURES || !existsSync(CHAT_FIXTURE)) writeFileSync(CHAT_FIXTURE, JSON.stringify(rec, null, 2) + '\n')
    expect(JSON.parse(readFileSync(CHAT_FIXTURE, 'utf8'))).toEqual(rec)
    expect(body.tool_results).toHaveLength(2)
  })

  it('tool_result shape matches tool_result_contract.json', async () => {
    const contract = JSON.parse(readFileSync(CONTRACT, 'utf8'))
    const { body } = await step3Body()
    const handoffD = new FakeDriver({ replies: [{ status: 'refused', refusal_code: 'ui_sensitive_field' }, done()] })
    const s = await run(initialState(7), START(), handoffD)
    await run(s, { type: 'resume' }, handoffD)
    const produced = [...body.tool_results, handoffD.bodies[1].tool_results[0]]
    const keys = (o: object) => Object.keys(o).sort()
    for (const tr of produced) {
      expect(keys(tr)).toEqual(contract.keys)
      expect(keys(tr.output)).toEqual(contract.output_keys)
      expect(tr.args).toEqual({})
      expect(tr.tool_name).toMatch(new RegExp(contract.tool_name_pattern))
    }
    expect(produced.at(-1)).toEqual({ ...contract.examples.user_handoff, output: { ...contract.examples.user_handoff.output, url: '/' } })
  })
})
