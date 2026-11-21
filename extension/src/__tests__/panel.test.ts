import { describe, expect, it, vi } from 'vitest'
import { HANDOFF_TRUST_TEXT, render, type LocalState, type PanelActions } from '../panel-view'
import type { PanelState } from '../protocol'
import { mountPanel } from '../sidepanel'
import { fakeChrome } from './fake-chrome'

const base: PanelState = {
  auth: { kind: 'account', username: 'an' }, connected: true, busy: false, turns: [], card: null, handoff: null,
  grant: null, quota: { limit: 200, used: 3, resets_at: '2026-11-21T00:00:00Z' }, error: null, history: null,
  backend: 'https://agent.example',
}
const local = (): LocalState => ({ authView: 'login', showHistory: false, draft: '' })
function actions(): PanelActions & Record<string, ReturnType<typeof vi.fn>> {
  const names = ['login', 'register', 'guest', 'logout', 'setAuthView', 'send', 'stop', 'confirm', 'cancel', 'resume',
    'grantSite', 'connectBackend', 'openHistory', 'closeHistory', 'clearHistory', 'openOptions', 'draft', 'setPageText']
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
