// @vitest-environment-options {"url": "https://shop.example/shop"}
// In-process integration: the real service worker + the real content script on a jsdom page,
// a fake chrome.* bus and a scripted fake backend. No browser needed.
import { readFileSync, readdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createHandler } from '../content'
import type { CsRequest, PanelState } from '../protocol'

const PAGE = 'https://shop.example'
const BACKEND = 'https://agent.example'

interface Env {
  states: PanelState[]
  fetches: Array<{ path: string; body: Record<string, unknown> | null; auth: string | undefined }>
  replies: Array<Record<string, unknown>>
  session: Record<string, unknown>
  local: Record<string, unknown>
  sw: typeof import('../service-worker')
  send(cmd: unknown): Promise<void>
}

async function boot(opts: { granted?: string[] } = {}): Promise<Env> {
  vi.resetModules()
  document.title = 'Shop'
  document.body.innerHTML = '<button type="button" id="add">Add to cart</button><p id="msg"></p>'
  document.getElementById('add')!.addEventListener('click', () => (document.getElementById('msg')!.textContent = 'Added!'))
  const cs = createHandler({ doc: document, win: window as Window & typeof globalThis, runtimeId: 'ext-id' })
  const states: PanelState[] = []
  const fetches: Env['fetches'] = []
  const replies: Env['replies'] = []
  // Account 'an' already allowed the page site (Chrome permission + its own allow list).
  const local: Record<string, unknown> = { backend: BACKEND, siteGrants: { 'account:an': [PAGE] } }
  const session: Record<string, unknown> = {}
  const granted = new Set(opts.granted ?? [`${BACKEND}/*`, `${PAGE}/*`])
  let onConnect: ((p: unknown) => void) | null = null
  const store = (o: Record<string, unknown>) => ({
    get: async (k: string | string[]) => Object.fromEntries((Array.isArray(k) ? k : [k]).filter((x) => x in o).map((x) => [x, structuredClone(o[x])])),
    set: async (v: Record<string, unknown>) => void Object.assign(o, structuredClone(v)),
    remove: async (k: string | string[]) => void (Array.isArray(k) ? k : [k]).forEach((x) => delete o[x]),
  })
  ;(globalThis as Record<string, unknown>).chrome = {
    runtime: { id: 'ext-id', getManifest: () => ({ version: '0.1.0' }), onConnect: { addListener: (fn: (p: unknown) => void) => (onConnect = fn) } },
    storage: { local: store(local), session: store(session), onChanged: { addListener: () => undefined } },
    permissions: { contains: async ({ origins }: { origins: string[] }) => origins.every((o) => granted.has(o)) },
    sidePanel: { setPanelBehavior: async () => undefined },
    scripting: { executeScript: async () => [] },
    tabs: {
      get: async (id: number) => ({ id, url: PAGE + '/shop', status: 'complete' }),
      sendMessage: async (_id: number, msg: CsRequest) => cs(msg, { id: 'ext-id' }),
      onUpdated: { addListener: () => undefined, removeListener: () => undefined },
      query: () => {
        throw new Error('the service worker must never call tabs.query')
      },
    },
  }
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    const path = url.replace(BACKEND, '')
    const body = init.body ? JSON.parse(String(init.body)) : null
    fetches.push({ path, body, auth: (init.headers as Record<string, string>).Authorization })
    const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { 'Content-Type': 'application/json' } })
    const quota = { limit: 200, used: 1, resets_at: '2026-11-21T00:00:00Z' }
    if (path === '/v1/ext/login') {
      return body.password === 'right-password'
        ? json({ token: 'wa_pt_aaaaaaaaaaaa_tok', token_id: 't', kind: 'account', username: body.username, expires_at: null, quota })
        : json({ error: { code: 'invalid_credentials', message: 'no' } }, 401)
    }
    if (path === '/v1/ext/me') return json({ kind: 'account', username: 'an', quota, history: true })
    if (path === '/v1/events') return json({ accepted: 1 })
    if (path === '/v1/ext/feedback') return body.note === 'FAIL' ? json({ error: { code: 'x' } }, 500) : new Response(null, { status: 204 })
    if (path === '/v1/chat' || path.startsWith('/v1/confirm/')) return json(replies.shift() ?? { status: 'done', answer: 'end' })
    return json({ error: { code: 'not_found' } }, 404)
  }) as typeof fetch
  const sw = await import('../service-worker')
  const posted: PanelState[] = states
  onConnect!({
    name: 'panel',
    sender: { id: 'ext-id', url: 'chrome-extension://ext-id/sidepanel.html' },
    postMessage: (m: { state: PanelState }) => posted.push(structuredClone(m.state)),
    disconnect: () => undefined,
    onDisconnect: { addListener: () => undefined },
    onMessage: { addListener: () => undefined },
  })
  return { states, fetches, replies, session, local, sw, send: (cmd) => sw.handle(cmd as never) }
}

let env: Env
beforeEach(async () => {
  env = await boot()
})
afterEach(() => {
  delete (globalThis as Record<string, unknown>).chrome
})

const last = () => env.states.at(-1)!

describe('service worker (in-process)', () => {
  it('wrong password shows a friendly error and stores no token', async () => {
    await env.send({ type: 'login', username: 'an', password: 'nope' })
    expect(last().error).toBe('Wrong username or password.')
    expect(env.local.auth).toBeUndefined()
  })

  it('login → ask → click on the real page → answer; token only in Authorization', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    expect(last().auth).toEqual({ kind: 'account', username: 'an' })
    expect(JSON.stringify(env.states)).not.toContain('wa_pt_')

    // The server plans a click on whatever ref the snapshot gave "Add to cart".
    const origPush = env.replies.push.bind(env.replies)
    origPush({ status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'p0' }, { status: 'done', answer: 'Added to your cart.' })
    await env.send({ type: 'start', text: 'add it to my cart', tabId: 5 })

    expect(document.getElementById('msg')!.textContent).toBe('Added!')
    const chats = env.fetches.filter((f) => f.path === '/v1/chat')
    expect(chats).toHaveLength(2)
    expect(chats.every((c) => c.auth === 'Bearer wa_pt_aaaaaaaaaaaa_tok')).toBe(true)
    expect(JSON.stringify(chats.map((c) => c.body))).not.toContain('wa_pt_')
    expect((chats[1].body!.tool_results as unknown[]).length).toBe(1)
    const s = last()
    expect(s.busy).toBe(false)
    expect(s.turns.map((t) => t.role)).toEqual(['user', 'step', 'assistant'])
    expect(s.turns.at(-1)!.text).toBe('Added to your cart.')
    expect(JSON.stringify(env.session)).toContain('"phase":"END"')
  })

  it('start without sign-in asks to sign in and calls nothing', async () => {
    await env.send({ type: 'start', text: 'hi', tabId: 5 })
    expect(last().error).toBe('Please sign in first.')
    expect(env.fetches.filter((f) => f.path === '/v1/chat')).toHaveLength(0)
  })

  it('ungranted site shows the grant button and uploads nothing', async () => {
    env = await boot({ granted: [`${BACKEND}/*`] })
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    await env.send({ type: 'start', text: 'add it', tabId: 5 })
    expect(last().grant).toEqual({ origin: PAGE })
    expect(env.fetches.filter((f) => f.path === '/v1/chat')).toHaveLength(0)
  })

  it('needs_confirmation shows the card and waits; confirm runs the step', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({
      status: 'needs_confirmation',
      plan: { plan_id: 'P1', action_name: 'ui_click', ui: { tool: 'ui_click', page: '/shop', reason: 'Adds an item',
        elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Add to cart', href: '', value: null }] } },
    })
    await env.send({ type: 'start', text: 'add it', tabId: 5 })
    expect(last().card?.planId).toBe('P1')
    expect(document.getElementById('msg')!.textContent).toBe('')
    expect(env.fetches.some((f) => f.path.startsWith('/v1/confirm/'))).toBe(false)

    env.replies.push({ status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'P1' }, { status: 'done', answer: 'Done.' })
    await env.send({ type: 'confirm' })
    expect(env.fetches.filter((f) => f.path === '/v1/confirm/P1')).toHaveLength(1)
    expect(document.getElementById('msg')!.textContent).toBe('Added!')
    expect(last().card).toBeNull()
  })

  it('L3 verify card: the typed code reaches /v1/confirm, never storage', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({
      status: 'needs_verification',
      plan: { plan_id: 'P3', action_name: 'ui_click', sensitivity: 3, verification_channel: 'ui_fixed_code',
        ui: { tool: 'ui_click', page: '/checkout', reason: 'danger_l3:pay',
          elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Pay now', href: '', value: null }] } },
    })
    await env.send({ type: 'start', text: 'pay', tabId: 5 })
    expect(last().card?.verify).toBe(true)
    expect(env.fetches.some((f) => f.path.startsWith('/v1/confirm/'))).toBe(false)

    env.replies.push({ status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'P3' }, { status: 'done', answer: 'Done.' })
    await env.send({ type: 'confirm', code: '000000' })
    const sent = env.fetches.filter((f) => f.path === '/v1/confirm/P3')
    expect(sent).toHaveLength(1)
    expect(sent[0].body?.code).toBe('000000')
    expect(last().card).toBeNull()
  })

  it('service worker restart restores the card from session storage', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({
      status: 'needs_confirmation',
      plan: { plan_id: 'P1', action_name: 'ui_click', ui: { tool: 'ui_click', page: '/shop', reason: 'r',
        elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Add to cart', href: '', value: null }] } },
    })
    await env.send({ type: 'start', text: 'add it', tabId: 5 })
    const saved = structuredClone(env.session)
    // New worker instance, same storage + same page (content script keeps its registry).
    vi.resetModules()
    const sw2 = await import('../service-worker')
    await (globalThis as { chrome: { storage: { session: { set(v: unknown): Promise<void> } } } }).chrome.storage.session.set(saved)
    const restored = await sw2.restore(5)
    expect(restored?.phase).toBe('CARD')
  })
})

describe('source invariants', () => {
  const SRC = resolve(__dirname, '..')
  const strip = (src: string) => src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:])\/\/.*$/gm, '$1')
  const srcFiles = readdirSync(SRC).filter((f) => f.endsWith('.ts')).map((f) => [f, strip(readFileSync(join(SRC, f), 'utf8'))] as const)
  it('no innerHTML / outerHTML / insertAdjacentHTML / eval in extension sources', () => {
    for (const [f, src] of srcFiles) expect([f, /innerHTML|outerHTML|insertAdjacentHTML|\beval\(|new Function/.test(src)]).toEqual([f, false])
  })
  it('the service worker never calls tabs.query', () => {
    const sw = srcFiles.find(([f]) => f === 'service-worker.ts')![1]
    expect(sw).not.toMatch(/tabs\.query/)
  })
})

describe('service worker restart via the panel', () => {
  it('hello with the tab id restores a pending card in a fresh worker', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({
      status: 'needs_confirmation',
      plan: { plan_id: 'P7', action_name: 'ui_click', ui: { tool: 'ui_click', page: '/shop', reason: 'r',
        elements: [{ target: 'e1', tag: 'button', type: 'button', role: '', label: 'Add to cart', href: '', value: null }] } },
    })
    await env.send({ type: 'start', text: 'add it', tabId: 5 })
    vi.resetModules()
    const sw2 = await import('../service-worker')
    await sw2.handle({ type: 'hello', tabId: 5 })
    env.replies.push({ status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'P7' }, { status: 'done', answer: 'ok' })
    await sw2.handle({ type: 'confirm' })
    expect(env.fetches.filter((f) => f.path === '/v1/confirm/P7')).toHaveLength(1)
    expect(document.getElementById('msg')!.textContent).toBe('Added!')
  })
})

describe('panel port trust', () => {
  it('only our own panel page may connect', async () => {
    const { trustedPort } = await import('../service-worker')
    const port = (url: string, id = 'ext-id', name = 'panel') => ({ name, sender: { id, url } }) as chrome.runtime.Port
    expect(trustedPort(port('chrome-extension://ext-id/sidepanel.html'), 'ext-id')).toBe(true)
    expect(trustedPort(port('chrome-extension://ext-id/sidepanel.html?tab=3'), 'ext-id')).toBe(true)
    expect(trustedPort(port('https://evil.example/sidepanel.html'), 'ext-id')).toBe(false) // content script
    expect(trustedPort(port('chrome-extension://ext-id/options.html'), 'ext-id')).toBe(false)
    expect(trustedPort(port('chrome-extension://other/sidepanel.html', 'other'), 'ext-id')).toBe(false)
    expect(trustedPort(port('chrome-extension://ext-id/sidepanel.html', 'ext-id', 'x'), 'ext-id')).toBe(false)
  })
})

describe('error mapping', () => {
  it('server errors are network, page/channel errors are page_changed', async () => {
    const { errorReason } = await import('../service-worker')
    const { ApiError, AuthError } = await import('../api')
    expect(errorReason(new AuthError(401, 'x', 'x'))).toBe('auth')
    expect(errorReason(new ApiError(500, 'x', 'x'))).toBe('network')
    expect(errorReason(new TypeError('Failed to fetch'))).toBe('network')
    expect(errorReason(new Error('The message port closed before a response was received.'))).toBe('page_changed')
  })
})

describe('waitForReady (fake timers)', () => {
  function api(states: Array<{ status: string; ready: string; url?: string }>) {
    let i = 0
    const cur = () => states[Math.min(i, states.length - 1)]
    return {
      tick: () => i++,
      api: {
        tabs: {
          get: async () => ({ id: 1, status: cur().status, url: cur().url ?? 'https://shop.example/p' }),
          onUpdated: { addListener: () => undefined, removeListener: () => undefined },
        },
        scripting: { executeScript: async () => [{ result: [cur().ready, cur().url ?? 'https://shop.example/p'] }] },
      } as unknown as Pick<typeof chrome, 'tabs' | 'scripting'>,
    }
  }

  it('a parsed DOM counts as loaded before the load event (images still loading)', async () => {
    vi.useFakeTimers()
    const { waitForReady } = await import('../service-worker')
    const a = api([{ status: 'loading', ready: 'loading' }, { status: 'loading', ready: 'interactive' }])
    let got: unknown = undefined
    void waitForReady(1, 15000, a.api, 400).then((t) => (got = t))
    await vi.advanceTimersByTimeAsync(500)
    expect(got).toBeUndefined()
    a.tick()
    await vi.advanceTimersByTimeAsync(450)
    expect(got).toMatchObject({ id: 1 })
    vi.useRealTimers()
  })

  it('a page that never parses times out with null', async () => {
    vi.useFakeTimers()
    const { waitForReady } = await import('../service-worker')
    const a = api([{ status: 'loading', ready: 'loading' }])
    let got: unknown = undefined
    void waitForReady(1, 3000, a.api, 400).then((t) => (got = t))
    await vi.advanceTimersByTimeAsync(3100)
    expect(got).toBeNull()
    vi.useRealTimers()
  })

  it('the OLD document reporting interactive does not count (url must match the tab)', async () => {
    vi.useFakeTimers()
    const { waitForReady } = await import('../service-worker')
    const a = api([{ status: 'loading', ready: 'complete', url: undefined }])
    ;(a.api.scripting.executeScript as unknown) = async () => [{ result: ['complete', 'https://shop.example/old'] }]
    let got: unknown = undefined
    void waitForReady(1, 2000, a.api, 400).then((t) => (got = t))
    await vi.advanceTimersByTimeAsync(2100)
    expect(got).toBeNull()
    vi.useRealTimers()
  })
})

describe('waitForReady with a navigation in flight', () => {
  it('the old document is not "ready" while Chrome has a pendingUrl', async () => {
    vi.useFakeTimers()
    const { waitForReady } = await import('../service-worker')
    let pending = true
    const api = {
      tabs: {
        get: async () => (pending
          ? { id: 1, status: 'loading', url: 'https://shop.example/a', pendingUrl: 'https://shop.example/b' }
          : { id: 1, status: 'loading', url: 'https://shop.example/b' }),
        onUpdated: { addListener: () => undefined, removeListener: () => undefined },
      },
      // The OLD document answers complete for the OLD url (which still equals tab.url).
      scripting: { executeScript: async () => [{ result: pending ? ['complete', 'https://shop.example/a'] : ['interactive', 'https://shop.example/b'] }] },
    } as unknown as Pick<typeof chrome, 'tabs' | 'scripting'>
    let got: unknown = undefined
    void waitForReady(1, 15000, api, 400).then((t) => (got = t))
    await vi.advanceTimersByTimeAsync(1300)
    expect(got).toBeUndefined()
    pending = false
    await vi.advanceTimersByTimeAsync(450)
    expect(got).toMatchObject({ url: 'https://shop.example/b' })
    vi.useRealTimers()
  })
})

describe('per-account site allow list', () => {
  it('another account on the same Chrome profile is asked again', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    await env.send({ type: 'site', tabId: 5 })
    expect(last().site).toMatchObject({ origin: PAGE, granted: true, denied: false })

    await env.send({ type: 'logout' })
    await env.send({ type: 'login', username: 'binh', password: 'right-password' })
    await env.send({ type: 'site', tabId: 5 })
    expect(last().site).toMatchObject({ origin: PAGE, granted: false })   // Chrome allows it, binh has not
    await env.send({ type: 'start', text: 'add it', tabId: 5 })
    expect(last().grant).toEqual({ origin: PAGE })
    expect(env.fetches.filter((f) => f.path === '/v1/chat')).toHaveLength(0)

    await env.send({ type: 'granted', origin: PAGE })                       // binh allows it for himself
    expect((env.local.siteGrants as Record<string, string[]>)['account:binh']).toEqual([PAGE])
    expect((env.local.siteGrants as Record<string, string[]>)['account:an']).toEqual([PAGE])
    expect(last().site).toMatchObject({ granted: true })
  })

  it('a grant without the Chrome permission is ignored', async () => {
    await env.send({ type: 'login', username: 'binh', password: 'right-password' })
    await env.send({ type: 'granted', origin: 'https://not-permitted.example' })
    expect((env.local.siteGrants as Record<string, string[]>)['account:binh']).toBeUndefined()
  })

  it('per-site page-text switch is reflected in the site status', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    await env.send({ type: 'site', tabId: 5 })
    await env.send({ type: 'pageText', origin: PAGE, on: false })
    expect(last().site).toMatchObject({ readText: false })
    expect(env.local.pageTextOff).toEqual([PAGE])
  })

  it('account keys separate accounts and guest devices', async () => {
    const { accountKey } = await import('../service-worker')
    expect(accountKey({ token: 't', kind: 'account', username: 'An' })).toBe('account:an')
    expect(accountKey({ token: 'wa_pt_x', kind: 'guest', username: null, token_id: 'g1' })).toBe('guest:g1')
    expect(accountKey(null)).toBeNull()
  })
})


describe('concurrent commands', () => {
  it('a hello racing a start never erases the reply', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({ status: 'answered', answer: 'Here you go.' })
    await Promise.all([env.send({ type: 'hello', tabId: 5 }), env.send({ type: 'start', text: 'what is this?', tabId: 5 }),
      env.send({ type: 'site', tabId: 5 })])
    expect(last().turns.map((t) => t.role)).toEqual(['user', 'assistant'])
  })
})

describe('feedback', () => {
  it('an answer carries its loop id; feedback posts it and marks the turn', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({ status: 'answered', answer: 'It costs 5$.' })
    await env.send({ type: 'start', text: 'how much?', tabId: 5 })
    const ans = last().turns.at(-1)!
    expect(ans.role).toBe('assistant')
    expect(ans.turnId).toMatch(/^ext-[0-9a-f-]{36}$/)
    expect(ans.outcome).toBe('answered')

    await env.send({ type: 'feedback', turnId: ans.turnId, rating: 'down', reasons: ['wrong_answer'], note: 'sai giá' })
    const fb = env.fetches.find((f) => f.path === '/v1/ext/feedback')!
    expect(fb.auth).toBe('Bearer wa_pt_aaaaaaaaaaaa_tok')
    expect(fb.body).toMatchObject({ turn_id: ans.turnId, rating: 'down', reasons: ['wrong_answer'], note: 'sai giá', outcome: 'answered' })
    expect(String(fb.body!.origin)).toMatch(/^https?:\/\/[^/]+$/)
    expect(last().turns.at(-1)!.feedback).toBe('down')
  })

  it('a 👎 with context sends the page as it is now, once; unticked or 👍 sends no page', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({ status: 'answered', answer: 'ok' })
    await env.send({ type: 'start', text: 'q', tabId: 5 })
    const id = last().turns.at(-1)!.turnId!
    const fbs = () => env.fetches.filter((f) => f.path === '/v1/ext/feedback').map((f) => f.body!)
    await env.send({ type: 'feedback', turnId: id, rating: 'down', reasons: [], note: '', context: true })
    expect(fbs()[0]).toMatchObject({ rating: 'down', context: true })
    expect((fbs()[0].final_page as { url: string }).url).toMatch(/^https?:\/\//)
    await env.send({ type: 'feedback', turnId: id, rating: 'down', reasons: ['slow'], note: '', context: true })
    expect(fbs()[1]).toMatchObject({ context: true })
    expect(fbs()[1].final_page).toBeUndefined() // the form's Send: page already captured
    await env.send({ type: 'feedback', turnId: id, rating: 'down', reasons: [], note: '', context: false })
    expect(fbs()[2]).toMatchObject({ context: false })
    expect(fbs()[2].final_page).toBeUndefined()
    await env.send({ type: 'feedback', turnId: id, rating: 'up', reasons: [], note: '' })
    expect('context' in fbs()[3]).toBe(false)
    expect(fbs()[3].final_page).toBeUndefined()
  })

  it('no page is sent when the open tab is another site', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({ status: 'answered', answer: 'ok' })
    await env.send({ type: 'start', text: 'q', tabId: 5 })
    const turn = last().turns.at(-1)!
    ;(chrome.tabs as unknown as { get: (id: number) => Promise<unknown> }).get = async (i: number) => ({ id: i, url: 'https://other.example/x', status: 'complete' })
    await env.send({ type: 'feedback', turnId: turn.turnId!, rating: 'down', reasons: [], note: '', context: true })
    const fb = env.fetches.filter((f) => f.path === '/v1/ext/feedback').at(-1)!.body!
    expect(fb.context).toBe(true)
    expect(fb.final_page).toBeUndefined()
  })

  it('a failed send keeps the buttons and shows an error; an unknown turn sends nothing', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({ status: 'answered', answer: 'ok' })
    await env.send({ type: 'start', text: 'q', tabId: 5 })
    const id = last().turns.at(-1)!.turnId!
    await env.send({ type: 'feedback', turnId: id, rating: 'down', reasons: [], note: 'FAIL' })
    expect(last().error).toBe('Could not send your feedback. Please try again.')
    expect(last().turns.at(-1)!.feedback).toBeUndefined()
    const sent = env.fetches.filter((f) => f.path === '/v1/ext/feedback').length
    await env.send({ type: 'feedback', turnId: 'ext-unknown', rating: 'up', reasons: [], note: '' })
    expect(env.fetches.filter((f) => f.path === '/v1/ext/feedback').length).toBe(sent)
  })
})

describe('fixed texts follow the request language', () => {
  it('a Vietnamese request gets a Vietnamese refusal; English stays English', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    env.replies.push({ status: 'refused', refusal_code: 'ui_level_refused' })
    await env.send({ type: 'start', text: 'mở trang thanh toán giúp tôi', tabId: 5 })
    expect(last().turns.at(-1)!.text).toBe('Trợ lý bị chặn làm thao tác đó trên trang này.')
    env.replies.push({ status: 'refused', refusal_code: 'ui_level_refused' })
    await env.send({ type: 'start', text: 'open the checkout page', tabId: 5 })
    expect(last().turns.at(-1)!.text).toMatch(/^That action is blocked/)
    env.replies.push({ status: 'blocked', refusal_code: 'verification_locked' })
    await env.send({ type: 'start', text: 'thanh toán đơn hàng giúp tôi', tabId: 5 })
    expect(last().turns.at(-1)!.text).toMatch(/^Nhập sai mã quá nhiều lần/)
    env.replies.push({ status: 'refused', refusal_code: 'ui_invalid_step' })
    await env.send({ type: 'start', text: 'lọc điểm từ 0 tới 2', tabId: 5 })
    expect(last().turns.at(-1)!.text).toMatch(/^Tôi chưa biết cách làm bước đó/)
  })
})

describe('builds and sliders', () => {
  it('the panel state carries the build baked into the worker, not the manifest on disk', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    expect(last().build).toBe(__WEBAGENT_VERSION__)
    expect(last().build).toMatch(/^0\.1\.\d+\.\d+$/)
  })

  it('a slider that will not move asks the user to drag it', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    document.body.innerHTML = '<div>Price</div><div role="slider" aria-valuenow="5" aria-valuemin="0" aria-valuemax="9"></div>'
    env.replies.push({ status: 'execute', tool_name: 'ui_fill', plan_id: 'S', args: { fields: [{ target: 'e1', value: '7' }] } })
    await env.send({ type: 'start', text: 'đặt giá 7', tabId: 5 })
    await vi.waitFor(() => expect(last().turns.at(-1)!.text).toMatch(/^Tôi không kéo được thanh trượt/), 5000)
  })
})

describe('slow navigation', () => {
  it('a document replaced before the step reached it is read again; the step is not recorded as done', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    document.body.innerHTML = '<button type="button">Dates</button>'
    const tabs = (globalThis as unknown as { chrome: typeof chrome }).chrome.tabs
    const real = tabs.sendMessage
    let dropped = 0
    tabs.sendMessage = (async (id: number, msg: { kind: string }, o: unknown) => {
      if (msg.kind === 'exec' && dropped++ === 0) throw new Error('Could not establish connection. Receiving end does not exist.')
      return (real as unknown as (...a: unknown[]) => unknown)(id, msg, o)
    }) as never
    env.replies.push({ status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'p1' })
    env.replies.push({ status: 'done', answer: 'The results are shown.' })
    await env.send({ type: 'start', text: 'find hotels', tabId: 5 })
    expect(last().turns.at(-1)!.text).toBe('The results are shown.')
    expect(last().turns.filter((t) => t.role === 'step')).toEqual([])
    expect(env.fetches.filter((f) => f.path === '/v1/chat').at(-1)!.body!.tool_results).toEqual([])
    tabs.sendMessage = real
  })

  it('a quiet page whose tab is already loading the next URL counts as navigated, not "no visible change"', async () => {
    await env.send({ type: 'login', username: 'an', password: 'right-password' })
    document.body.innerHTML = `<a href="/next" id="go">Next page</a><p>${'Some text. '.repeat(30)}</p>` // not an empty page
    document.getElementById('go')!.addEventListener('click', (e) => e.preventDefault()) // the old page shows nothing
    const tabs = (globalThis as unknown as { chrome: typeof chrome }).chrome.tabs
    const real = tabs.get
    let execDone = false
    let calls = 0
    tabs.get = (async (id: number) => {
      if (!execDone) return real(id)
      calls += 1
      // Chrome has started the navigation (pendingUrl) while the old document is still showing.
      return calls < 3
        ? { id, url: 'https://shop.example/shop', pendingUrl: 'https://shop.example/next', status: 'loading' }
        : { id, url: 'https://shop.example/next', status: 'complete' }
    }) as never
    env.replies.push({ status: 'execute', tool_name: 'ui_click', args: { target: 'e1' }, plan_id: 'p1' })
    // Flip to "navigating" once the loop is under way: the tabs.get calls after the click see it.
    const send = env.send({ type: 'start', text: 'open the next page', tabId: 5 })
    setTimeout(() => (execDone = true), 0)
    env.replies.push({ status: 'done', answer: 'Opened the next page.' })
    await send
    const steps = last().turns.filter((t) => t.role === 'step').map((t) => t.text)
    expect(steps.join(' ')).not.toContain('no visible change')
    expect(last().turns.at(-1)!.text).toBe('Opened the next page.')
    tabs.get = real
  })
})
