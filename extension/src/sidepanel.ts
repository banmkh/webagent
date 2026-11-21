// Side panel controller: holds only UI-local state (which auth form, draft text) and forwards user
// intents to the service worker over the `panel` port. The SW owns the token and the loop; the
// panel never sees the token and re-renders the whole view from each PanelState it receives.
import type { PanelCommand, PanelState } from './protocol'
import { render, type LocalState, type PanelActions } from './panel-view'

export function originPattern(origin: string): string {
  return `${new URL(origin).origin}/*`
}

export function mountPanel(doc: Document, rt: typeof chrome): { update(s: PanelState): void } {
  const app = doc.getElementById('app') as HTMLElement
  // MV3 stops an idle service worker (~30 s), which disconnects this port. Every send goes through
  // `post`, which reconnects transparently (the fresh worker restores the tab's loop on hello) and
  // retries once — without this, Send/Enter silently did nothing after the panel sat idle.
  let port: chrome.runtime.Port | null = null
  let lastHelloTab: number | undefined
  const onMessage = (msg: { type: string; state?: PanelState }): void => handleMessage(msg)
  const connect = (): chrome.runtime.Port => {
    const p = rt.runtime.connect({ name: 'panel' })
    p.onMessage.addListener(onMessage)
    p.onDisconnect.addListener(() => {
      if (port === p) port = null
    })
    port = p
    return p
  }
  const post = (cmd: PanelCommand): void => {
    if (cmd.type === 'hello') lastHelloTab = cmd.tabId
    const fresh = port === null
    const p = port ?? connect()
    // A new worker knows nothing yet: say hello first so it restores auth and the tab's loop.
    if (fresh && cmd.type !== 'hello') p.postMessage({ type: 'hello', tabId: lastHelloTab } satisfies PanelCommand)
    try {
      p.postMessage(cmd)
    } catch {
      port = null
      const again = connect()
      if (cmd.type !== 'hello') again.postMessage({ type: 'hello', tabId: lastHelloTab } satisfies PanelCommand)
      again.postMessage(cmd)
    }
  }
  const local: LocalState = { authView: 'login', showHistory: false, draft: '' }
  let state: PanelState | null = null

  const paint = (): void => {
    if (!state) return
    const hadFocus = doc.activeElement?.getAttribute('name') === 'message'
    app.replaceChildren(render(doc, state, local, actions))
    if (hadFocus) (app.querySelector('textarea[name="message"]') as HTMLTextAreaElement | null)?.focus()
  }

  const actions: PanelActions = {
    login: (username, password) => post({ type: 'login', username, password }),
    register: (username, password, inviteCode) => post({ type: 'register', username, password, inviteCode }),
    guest: () => post({ type: 'guest' }),
    logout: () => post({ type: 'logout' }),
    setAuthView: (v) => {
      local.authView = v
      paint()
    },
    send: async (text) => {
      const [tab] = await rt.tabs.query({ active: true, currentWindow: true })
      if (tab?.id === undefined) return
      local.draft = ''
      post({ type: 'start', text, tabId: tab.id })
    },
    stop: () => post({ type: 'stop' }),
    confirm: () => post({ type: 'confirm' }),
    cancel: () => post({ type: 'cancel' }),
    resume: () => post({ type: 'resume' }),
    grantSite: async (origin) => {
      // Must run inside the click (user gesture) — permissions.request is refused otherwise.
      const ok = await rt.permissions.request({ origins: [originPattern(origin)] })
      if (ok) post({ type: 'granted', origin })
    },
    connectBackend: async () => {
      if (!state?.backend) return rt.runtime.openOptionsPage()
      const ok = await rt.permissions.request({ origins: [originPattern(state.backend)] })
      if (ok) post({ type: 'hello', tabId: -1 })
    },
    openHistory: () => {
      local.showHistory = true
      post({ type: 'history' })
      paint()
    },
    closeHistory: () => {
      local.showHistory = false
      paint()
    },
    clearHistory: () => post({ type: 'clearHistory' }),
    openOptions: () => void rt.runtime.openOptionsPage(),
    draft: (text) => {
      local.draft = text
    },
    setPageText: async (origin, on) => {
      const { pageTextOff } = await rt.storage.local.get('pageTextOff')
      const off = new Set(Array.isArray(pageTextOff) ? (pageTextOff as string[]) : [])
      if (on) off.delete(origin)
      else off.add(origin)
      await rt.storage.local.set({ pageTextOff: [...off] })
      local.pageSite = { origin, on }
      paint()
    },
  }

  // Which site the per-site "read page text" toggle refers to: the active tab's http(s) origin.
  const refreshSite = async (): Promise<void> => {
    try {
      const [tab] = await rt.tabs.query({ active: true, currentWindow: true })
      const origin = tab?.url && /^https?:/.test(tab.url) ? new URL(tab.url).origin : ''
      if (!origin) {
        local.pageSite = null
      } else {
        const { pageTextOff } = await rt.storage.local.get('pageTextOff')
        local.pageSite = { origin, on: !(Array.isArray(pageTextOff) && (pageTextOff as string[]).includes(origin)) }
      }
    } catch {
      local.pageSite = null
    }
    paint()
  }
  void refreshSite()
  rt.tabs.onActivated?.addListener(() => void refreshSite())
  rt.tabs.onUpdated?.addListener((_id, info) => {
    if (info.url) void refreshSite()
  })

  // Bench build only (`npm run build:bench`): sidepanel.html?tab=<id>&autostart=<msg>&rid=<run_id>
  // starts one loop on that tab once signed in. Vite drops this block from the production build.
  let autostart: { tabId: number; text: string; runId: string } | null = null
  if (import.meta.env.MODE === 'bench') {
    const q = new URLSearchParams(doc.defaultView?.location.search ?? '')
    const tabId = Number(q.get('tab'))
    const text = q.get('autostart') ?? ''
    if (Number.isInteger(tabId) && tabId >= 0 && text) autostart = { tabId, text, runId: q.get('rid') ?? '' }
  }

  function handleMessage(msg: { type: string; state?: PanelState }): void {
    if (msg.type === 'state' && msg.state) {
      state = msg.state
      if (autostart && state.connected && state.auth.kind !== 'none') {
        const a = autostart
        autostart = null
        post({ type: 'start', text: a.text, tabId: a.tabId, runId: a.runId })
      }
      paint()
    }
  }
  connect()
  // Bench: the panel runs as a normal tab, so `?tab=` names the page tab instead of the active one.
  const benchTab = import.meta.env.MODE === 'bench' ? Number(new URLSearchParams(doc.defaultView?.location.search ?? '').get('tab')) : NaN
  if (Number.isInteger(benchTab) && benchTab >= 0) post({ type: 'hello', tabId: benchTab })
  else {
    void rt.tabs.query({ active: true, currentWindow: true }).then(
      ([tab]) => post({ type: 'hello', tabId: tab?.id }),
      () => post({ type: 'hello' }),
    )
  }
  return {
    update(s) {
      state = s
      paint()
    },
  }
}

if (typeof document !== 'undefined' && typeof chrome !== 'undefined' && chrome.runtime?.id && document.getElementById('app')) {
  mountPanel(document, chrome)
}
