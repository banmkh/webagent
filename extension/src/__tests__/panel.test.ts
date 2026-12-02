import { describe, expect, it, vi } from 'vitest'
import { HANDOFF_TRUST_TEXT, render, type LocalState, type PanelActions } from '../panel-view'
import type { PanelState } from '../protocol'
import { mountPanel, nextUnseen, restoreScroll, scrollState } from '../sidepanel'
import { fakeChrome } from './fake-chrome'

const base: PanelState = {
  auth: { kind: 'account', username: 'an' }, connected: true, busy: false, turns: [], card: null, handoff: null,
  grant: null, quota: { limit: 200, used: 3, resets_at: '2026-11-21T00:00:00Z' }, error: null, history: null,
  backend: 'https://agent.example',
  site: null,
}
const local = (): LocalState => ({ authView: 'login', showHistory: false, draft: '' })
function actions(): PanelActions & Record<string, ReturnType<typeof vi.fn>> {
  const names = ['login', 'register', 'guest', 'logout', 'setAuthView', 'send', 'stop', 'confirm', 'cancel', 'resume',
    'grantSite', 'connectBackend', 'openHistory', 'closeHistory', 'clearHistory', 'openOptions', 'reloadExtension', 'draft', 'setPageText', 'toggleTheme', 'setTheme', 'rate', 'openFeedback', 'downvote']
  return Object.fromEntries(names.map((n) => [n, vi.fn()])) as never
}
const view = (s: Partial<PanelState>, a = actions(), l = local()) => render(document, { ...base, ...s }, l, a)
const click = (root: HTMLElement, action: string) => (root.querySelector(`[data-action="${action}"]`) as HTMLButtonElement).click()

describe('panel view', () => {
  it('L2 card frozen label and value no Edit', () => {
    const a = actions()
    const root = view({
      card: { planId: 'P', tool: 'ui_fill', page: '/profile', reason: 'Changes your profile',
        elements: [{ target: 'e2', label: 'Display name', value: 'Nguyễn Văn A' }] },
    }, a)
    const card = root.querySelector('.card')!
    expect(card.querySelector('dt')!.textContent).toBe('Display name')
    expect(card.querySelector('dd')!.textContent).toBe('Nguyễn Văn A')
    expect(card.querySelectorAll('input, textarea, [contenteditable]')).toHaveLength(0)
    expect(card.textContent).not.toMatch(/edit/i)
    click(root, 'confirm')
    expect(a.confirm).toHaveBeenCalledOnce()
    expect((root.querySelector('textarea[name="message"]') as HTMLTextAreaElement).disabled).toBe(true)
  })

  it('L3 card asks for the fixed code and sends what was typed', () => {
    const a = actions()
    const root = view({
      card: { planId: 'P3', tool: 'ui_click', page: '/checkout', reason: 'danger_l3:pay', verify: true,
        elements: [{ target: 'e7', label: 'Pay now', value: null }] },
    }, a)
    const card = root.querySelector('.card.card-l3')!
    expect(card.textContent).toContain('000000')
    const input = card.querySelector('input[data-field="l3-code"]') as HTMLInputElement
    input.value = '000000'
    click(root, 'confirm')
    expect(a.confirm).toHaveBeenCalledWith('000000')
    input.value = '111111'
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
    expect(a.confirm).toHaveBeenLastCalledWith('111111')
  })

  it('L3 card shows a wrong-code error', () => {
    const root = view({
      card: { planId: 'P3', tool: 'ui_click', page: '/checkout', reason: 'r', verify: true, error: 'Wrong code. Type 000000 to confirm.',
        elements: [{ target: 'e7', label: 'Pay now', value: null }] },
    })
    expect(root.querySelector('.card-error')!.textContent).toMatch(/Wrong code/)
  })

  it('panel renders answer as text (html and markdown image inert)', () => {
    const evil = '<img src=x onerror="alert(1)"> ![t](https://evil.example/p.png) <script>x()</script>'
    const root = view({ turns: [{ role: 'assistant', text: evil, citations: [{ title: '<b>T</b>', source: 'javascript:alert(1)' }] }] })
    expect(root.querySelectorAll('img, script, b')).toHaveLength(0)
    expect(root.querySelector('.turn-text')!.textContent).toBe(evil)
    expect(root.querySelectorAll('a')).toHaveLength(0) // javascript: source is not linked
  })

  it('http(s) citation becomes a noopener link', () => {
    const root = view({ turns: [{ role: 'assistant', text: 'x', citations: [{ title: 'FAQ', source: 'https://shop.example/faq' }] }] })
    const a = root.querySelector('.cites a') as HTMLAnchorElement
    expect(a.href).toBe('https://shop.example/faq')
    expect(a.rel).toBe('noopener noreferrer')
  })

  it('handoff Continue sends resume', () => {
    const a = actions()
    const root = view({ handoff: { reason: 'challenge', detail: '.g-recaptcha' } }, a)
    click(root, 'resume')
    expect(a.resume).toHaveBeenCalledOnce()
  })

  it('handoff text has trust warning', () => {
    for (const reason of ['challenge', 'sensitive_field'] as const) {
      const root = view({ handoff: { reason, detail: '' } })
      expect(root.querySelector('.handoff')!.textContent).toContain(HANDOFF_TRUST_TEXT)
    }
  })

  it('token never rendered in panel DOM', () => {
    const fc = fakeChrome()
    fc.local.auth = { token: 'wa_pt_0123456789ab_SECRET', kind: 'account', username: 'an' }
    document.body.innerHTML = '<main id="app"></main>'
    const p = mountPanel(document, fc.chrome)
    p.update({ ...base, turns: [{ role: 'user', text: 'hi' }] })
    expect(document.body.innerHTML).not.toContain('wa_pt_')
    expect(JSON.stringify(fc.posted)).not.toContain('wa_pt_')
  })

  it('signed-out shows login, register adds invite field, guest button', () => {
    const a = actions()
    const l = local()
    let root = view({ auth: { kind: 'none' } }, a, l)
    expect(root.querySelector('input[name="invite"]')).toBeNull()
    l.authView = 'register'
    root = view({ auth: { kind: 'none' } }, a, l)
    expect(root.querySelector('input[name="invite"]')).not.toBeNull()
    click(root, 'guest')
    expect(a.guest).toHaveBeenCalledOnce()
  })

  it('login form submits credentials and clears the password box', () => {
    const a = actions()
    const root = view({ auth: { kind: 'none' } }, a)
    document.body.replaceChildren(root)
    ;(root.querySelector('input[name="username"]') as HTMLInputElement).value = ' an '
    const pw = root.querySelector('input[name="password"]') as HTMLInputElement
    pw.value = 'hunter22'
    root.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }))
    expect(a.login).toHaveBeenCalledWith('an', 'hunter22')
    expect(pw.value).toBe('')
  })

  it('grant button and quota line', () => {
    const a = actions()
    const root = view({ grant: { origin: 'https://shop.example' } }, a)
    click(root, 'grant')
    expect(a.grantSite).toHaveBeenCalledWith('https://shop.example')
    expect(root.querySelector('.quota')!.textContent).toContain('197 of 200')
  })

  it('backend not connected shows only the Allow banner', () => {
    const root = view({ connected: false })
    expect(root.querySelector('[data-action="connect"]')).not.toBeNull()
    expect(root.querySelector('textarea')).toBeNull()
  })

  it('busy shows Stop instead of Send', () => {
    const a = actions()
    const root = view({ busy: true }, a)
    click(root, 'stop')
    expect(a.stop).toHaveBeenCalledOnce()
  })

  it('per-site page text toggle reflects and changes the setting', () => {
    const a = actions()
    const l = { ...local(), pageSite: { origin: 'https://books.toscrape.com', on: true } }
    const root = view({}, a, l)
    const box = root.querySelector('[data-action="page-text"]') as HTMLInputElement
    expect(box.checked).toBe(true)
    expect(root.querySelector('.page-text')!.textContent).toContain('books.toscrape.com')
    box.checked = false
    box.dispatchEvent(new Event('change'))
    expect(a.setPageText).toHaveBeenCalledWith('https://books.toscrape.com', false)
  })
})

describe('panel connection', () => {
  it('reconnects after the service worker stops and still delivers the message', async () => {
    const ports: Array<{ sent: unknown[]; dead: boolean; disconnect: () => void }> = []
    const rt = {
      runtime: {
        connect: () => {
          const listeners: Array<() => void> = []
          const port = {
            sent: [] as unknown[],
            dead: false,
            postMessage(m: unknown) {
              if (port.dead) throw new Error('Attempting to use a disconnected port object')
              port.sent.push(m)
            },
            onMessage: { addListener: () => undefined },
            onDisconnect: { addListener: (fn: () => void) => listeners.push(fn) },
            disconnect: () => {
              port.dead = true
              listeners.forEach((f) => f())
            },
          }
          ports.push(port)
          return port
        },
        openOptionsPage: async () => undefined,
      },
      tabs: { query: async () => [{ id: 7, url: 'https://shop.example/' }], onActivated: { addListener: () => undefined }, onUpdated: { addListener: () => undefined } },
      storage: { local: { get: async () => ({}), set: async () => undefined } },
      permissions: { request: async () => true },
    } as unknown as typeof chrome
    document.body.innerHTML = '<main id="app"></main>'
    const panel = mountPanel(document, rt)
    await new Promise((r) => setTimeout(r, 0))
    panel.update({ ...base })
    expect(ports).toHaveLength(1)

    ports[0].disconnect() // Chrome stopped the idle worker
    const ta = document.querySelector('textarea[name="message"]') as HTMLTextAreaElement
    ta.value = 'add it'
    ta.closest('form')!.dispatchEvent(new Event('submit', { cancelable: true }))
    await new Promise((r) => setTimeout(r, 0))

    expect(ports).toHaveLength(2)
    expect(ports[1].sent).toEqual([{ type: 'hello', tabId: 7 }, { type: 'start', text: 'add it', tabId: 7 }])
  })
})

describe('panel: site status, colours, welcome', () => {
  const site = (o: Partial<{ granted: boolean; denied: boolean; on: boolean }>) =>
    ({ ...local(), pageSite: { origin: 'https://books.toscrape.com', on: true, granted: true, denied: false, ...o } })

  it('an ungranted site shows Allow as soon as the panel opens (no message needed)', () => {
    const a = actions()
    const root = view({ turns: [] }, a, site({ granted: false }))
    expect(root.querySelector('.site-banner')!.textContent).toContain('not enabled on books.toscrape.com')
    click(root, 'grant')
    expect(a.grantSite).toHaveBeenCalledWith('https://books.toscrape.com')
  })

  it('a granted site shows no banner; a denied site says so and offers no Allow', () => {
    expect(view({}, actions(), site({ granted: true })).querySelector('.site-banner')).toBeNull()
    const denied = view({}, actions(), site({ denied: true, granted: false }))
    expect(denied.querySelector('.site-banner')!.textContent).toContain('does not work on')
    expect(denied.querySelector('[data-action="grant"]')).toBeNull()
    expect(denied.querySelector('[data-action="page-text"]')).toBeNull()
  })

  it('colour picker: presets, custom colour and mode call setTheme', () => {
    const a = actions()
    const root = view({}, a, { ...local(), showTheme: true, theme: { preset: 'ocean', accent: '#2563eb', mode: 'auto' } })
    ;(root.querySelector('[data-preset="violet"]') as HTMLButtonElement).click()
    expect(a.setTheme).toHaveBeenLastCalledWith({ preset: 'violet', accent: '#7c3aed', mode: 'auto' })
    ;(root.querySelector('[data-mode="dark"]') as HTMLButtonElement).click()
    expect(a.setTheme).toHaveBeenLastCalledWith({ preset: 'ocean', accent: '#2563eb', mode: 'dark' })
    const pick = root.querySelector('[data-action="custom-colour"]') as HTMLInputElement
    pick.value = '#ff8800'
    pick.dispatchEvent(new Event('change'))
    expect(a.setTheme).toHaveBeenLastCalledWith({ preset: 'custom', accent: '#ff8800', mode: 'auto' })
  })

  it('welcome chips send a suggestion; the typing indicator is not a turn', () => {
    const a = actions()
    const root = view({ turns: [] }, a)
    ;(root.querySelector('.chip') as HTMLButtonElement).click()
    expect(a.send).toHaveBeenCalledWith('Summarize this page')
    const busy = view({ busy: true, turns: [{ role: 'user', text: 'hi' }] })
    expect(busy.querySelector('.typing')).not.toBeNull()
    expect([...busy.querySelectorAll('.turn')].map((t) => t.getAttribute('data-role'))).toEqual(['user'])
  })

  it('icons are SVG built without markup strings', () => {
    const root = view({ turns: [{ role: 'assistant', text: 'x' }] })
    expect(root.querySelectorAll('svg path').length).toBeGreaterThan(3)
    expect(root.querySelector('[data-action="send"]')!.getAttribute('aria-label')).toBe('Send')
  })
})

describe('per-answer feedback', () => {
  const answer = { role: 'assistant' as const, text: 'Done.', turnId: 'ext-L1', outcome: 'done', origin: 'https://shop.example' }

  it('thumbs up and thumbs down are both recorded at once', () => {
    const a = actions()
    const root = view({ turns: [answer] }, a)
    click(root, 'rate-up')
    expect(a.rate).toHaveBeenCalledWith('ext-L1', 'up', [], '')
    click(root, 'rate-down')
    expect(a.downvote).toHaveBeenCalledWith('ext-L1')
  })

  it('after a 👎 the optional details form stays open even though the vote is recorded', () => {
    const root = view({ turns: [{ ...answer, feedback: 'down' }] }, actions(), { ...local(), feedbackOpen: 'ext-L1' })
    expect(root.querySelector('[data-action="feedback-send"]')).not.toBeNull()
    expect(root.querySelector('.fb-title')!.textContent).toMatch(/optional/)
  })

  it('the form sends the chosen reasons and the note', () => {
    const a = actions()
    const l = { ...local(), feedbackOpen: 'ext-L1' }
    const root = view({ turns: [answer] }, a, l)
    const box = root.querySelector('[data-reason="stopped_early"]') as HTMLInputElement
    box.checked = true
    box.dispatchEvent(new Event('change'))
    const note = root.querySelector('textarea[name="feedback-note"]') as HTMLTextAreaElement
    note.value = ' only typed, never searched '
    note.dispatchEvent(new Event('input'))
    click(root, 'feedback-send')
    expect(a.rate).toHaveBeenCalledWith('ext-L1', 'down', ['stopped_early'], 'only typed, never searched', true)
    click(root, 'feedback-cancel')
    expect(a.openFeedback).toHaveBeenCalledWith(null)
  })

  it('the page-context box is ticked by default and can be unticked before Send', () => {
    const a = actions()
    const l = { ...local(), feedbackOpen: 'ext-L1' }
    const root = view({ turns: [answer] }, a, l)
    const box = root.querySelector('input[name="feedback-context"]') as HTMLInputElement
    expect(box.checked).toBe(true)
    expect(box.closest('label')!.textContent).toMatch(/page context/i)
    box.checked = false
    box.dispatchEvent(new Event('change'))
    click(root, 'feedback-send')
    expect(a.rate).toHaveBeenCalledWith('ext-L1', 'down', [], '', false)
  })

  it('a rated answer shows thanks; user turns, steps and saved history get no buttons', () => {
    const root = view({ turns: [{ role: 'user', text: 'hi' }, { role: 'step', text: 'filled' }, { ...answer, feedback: 'down' }] })
    expect(root.querySelector('[data-action="rate-up"]')).toBeNull()
    expect(root.querySelector('.feedback-done')!.getAttribute('data-feedback')).toBe('down')
    const hist = view({ history: [answer] }, actions(), { ...local(), showHistory: true })
    expect(hist.querySelector('[data-action="rate-up"]')).toBeNull()
  })

  it('a stopped loop (system turn) can be rated too', () => {
    const a = actions()
    const root = view({ turns: [{ role: 'system', text: 'Stopped after 8 steps.', turnId: 'ext-L2', outcome: 'step_limit' }] }, a)
    click(root, 'rate-down')
    expect(a.downvote).toHaveBeenCalledWith('ext-L2')
  })
})


describe('chat scroll survives a repaint', () => {
  const box = (top: number, height = 2000, client = 500) => ({ scrollTop: top, scrollHeight: height, clientHeight: client, style: { scrollBehavior: 'smooth' } })

  it('a reader at the bottom stays at the bottom when new turns arrive', () => {
    const before = scrollState(box(1500))
    expect(before.atBottom).toBe(true)
    const fresh = box(0, 2400)
    restoreScroll(fresh, before, false)
    expect(fresh.scrollTop).toBe(2400)
    expect(fresh.style.scrollBehavior).toBe('smooth') // restored after the instant jump
  })

  it('a reader scrolled up keeps their place', () => {
    const before = scrollState(box(600))
    expect(before.atBottom).toBe(false)
    const fresh = box(0, 2400)
    restoreScroll(fresh, before, false)
    expect(fresh.scrollTop).toBe(600)
  })

  it('sending a message always brings the bottom into view', () => {
    const fresh = box(0, 2400)
    restoreScroll(fresh, scrollState(box(100)), true)
    expect(fresh.scrollTop).toBe(2400)
  })

  it('first paint (no previous list) starts at the bottom', () => {
    const fresh = box(0, 2400)
    restoreScroll(fresh, scrollState(null), false)
    expect(fresh.scrollTop).toBe(2400)
  })
})


describe('new-messages pill (Messenger-style)', () => {
  it('counts turns that arrive while scrolled up, resets at the bottom or on send', () => {
    expect(nextUnseen(0, { atBottom: false }, 3, 5, false)).toBe(2)
    expect(nextUnseen(2, { atBottom: false }, 5, 6, false)).toBe(3)
    expect(nextUnseen(3, { atBottom: true }, 6, 7, false)).toBe(0)
    expect(nextUnseen(3, { atBottom: false }, 6, 7, true)).toBe(0)
    expect(nextUnseen(0, { atBottom: false }, 6, 6, false)).toBe(0)
  })
})

describe('old service worker', () => {
  it('a worker of another build shows the notice and its button reloads the extension', () => {
    const a = actions()
    expect(view({}, a).querySelector('[data-banner="stale"]')).toBeNull()
    const root = view({}, a, { ...local(), stale: true })
    expect(root.querySelector('[data-banner="stale"]')!.textContent).toContain('old version')
    click(root, 'reload-extension')
    expect(a.reloadExtension).toHaveBeenCalledOnce()
  })
})
