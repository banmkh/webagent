// Side panel controller: holds only UI-local state (which auth form, draft text) and forwards user
// intents to the service worker over the `panel` port. The SW owns the token and the loop; the
// panel never sees the token and re-renders the whole view from each PanelState it receives.
import type { PanelCommand, PanelState } from './protocol'
import { render, type LocalState, type PanelActions } from './panel-view'
import { applyTheme, DEFAULT_THEME, loadTheme, normalizeTheme, saveTheme } from './theme'

export function originPattern(origin: string): string {
  return `${new URL(origin).origin}/*`
}

// The panel re-renders from scratch on every state push, which used to reset the chat to the top.
// Keep the reader where they were: stuck to the bottom when they were there (or just sent a
// message), otherwise at the same offset while they read older turns.
interface Scrollable { scrollTop: number; scrollHeight: number; clientHeight: number; style: { scrollBehavior: string } }
export const NEAR_BOTTOM_PX = 48

export function scrollState(el: Scrollable | null): { top: number; atBottom: boolean } {
  if (!el) return { top: 0, atBottom: true }
  return { top: el.scrollTop, atBottom: el.scrollHeight - el.scrollTop - el.clientHeight <= NEAR_BOTTOM_PX }
}

export function restoreScroll(el: Scrollable | null, before: { top: number; atBottom: boolean }, forceBottom: boolean): void {
  if (!el) return
  const smooth = el.style.scrollBehavior
  el.style.scrollBehavior = 'auto' // no animated jump from 0 on every repaint
  el.scrollTop = forceBottom || before.atBottom ? el.scrollHeight : before.top
  el.style.scrollBehavior = smooth
}

// Messenger-style: while the reader is scrolled up, new turns do not move the view; they are
// counted and a "new messages" pill offers the jump. The reader's own message never counts.
export function nextUnseen(unseen: number, before: { atBottom: boolean }, prevCount: number, count: number, forceBottom: boolean): number {
  if (forceBottom || before.atBottom) return 0
  return unseen + Math.max(0, count - prevCount)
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
  const local: LocalState = { authView: 'login', showHistory: false, draft: '', theme: DEFAULT_THEME, showTheme: false }
  let state: PanelState | null = null
  let stickBottom = false // set when the user sends: their own message always comes into view
  let unseen = 0
  let lastCount = 0

  const paint = (): void => {
    if (!state) return
    const hadFocus = doc.activeElement?.getAttribute('name') === 'message'
    local.stale = state.build !== __WEBAGENT_VERSION__
    const site = state.site ?? null
    local.pageSite = site ? { origin: site.origin, on: site.readText, granted: site.granted, denied: site.denied } : null
    const before = scrollState(app.querySelector('.turns') as HTMLElement | null)
    app.replaceChildren(render(doc, state, local, actions))
    const list = app.querySelector('.turns') as HTMLElement | null
    restoreScroll(list, before, stickBottom)
    const count = state.turns.filter((x) => x.role !== 'user').length
    unseen = list ? nextUnseen(unseen, before, lastCount, count, stickBottom) : 0
    lastCount = count
    stickBottom = false
    if (list && unseen > 0) {
      const pill = doc.createElement('button')
      pill.type = 'button'
      pill.className = 'jump-new'
      pill.setAttribute('data-action', 'jump-new')
      pill.textContent = `↓ ${unseen} new message${unseen > 1 ? 's' : ''}`
      const clear = (): void => {
        unseen = 0
        pill.remove()
      }
      pill.addEventListener('click', () => {
        list.scrollTo({ top: list.scrollHeight, behavior: 'smooth' })
        clear()
      })
      list.addEventListener('scroll', () => {
        if (scrollState(list).atBottom) clear()
      })
      list.after(pill)
    }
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
      stickBottom = true
      post({ type: 'start', text, tabId: tab.id })
    },
    stop: () => post({ type: 'stop' }),
    confirm: (code?: string) => post(code === undefined ? { type: 'confirm' } : { type: 'confirm', code }),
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
    reloadExtension: () => rt.runtime.reload(),
    draft: (text) => {
      local.draft = text
    },
    setPageText: (origin, on) => post({ type: 'pageText', origin, on }),
    toggleTheme: () => {
      local.showTheme = !local.showTheme
      paint()
    },
    rate: (turnId, rating, reasons, note, context) => {
      local.feedbackOpen = null
      local.feedbackReasons = []
      local.feedbackNote = ''
      local.feedbackContext = true
      post({ type: 'feedback', turnId, rating, reasons, note, context: rating === 'down' && context !== false })
      paint()
    },
    downvote: (turnId) => {
      // Page context is on by default; the form shows the box so it can be unticked before Send.
      post({ type: 'feedback', turnId, rating: 'down', reasons: [], note: '', context: true })
      local.feedbackOpen = turnId
      local.feedbackReasons = []
      local.feedbackNote = ''
      local.feedbackContext = true
      paint()
    },
    openFeedback: (turnId) => {
      local.feedbackOpen = turnId
      local.feedbackReasons = []
      local.feedbackNote = ''
      paint()
    },
    setTheme: (t) => {
      local.theme = normalizeTheme(t)
      applyTheme(doc, local.theme)
      void saveTheme(rt, local.theme)
      paint()
    },
  }

  // The site status (allowed for THIS account / not yet / never) comes from the worker, which alone
  // knows the signed-in account; the panel only says which tab is active.
  const activeTab = async (): Promise<number | undefined> => {
    try {
      const [tab] = await rt.tabs.query({ active: true, currentWindow: true })
      return tab?.id
    } catch {
      return undefined
    }
  }
  rt.tabs.onActivated?.addListener((info) => post({ type: 'site', tabId: info.tabId }))
  rt.tabs.onUpdated?.addListener((id, info) => {
    if (info.url || info.status === 'complete') void activeTab().then((t) => t === id && post({ type: 'site', tabId: id }))
  })
  rt.permissions.onRemoved?.addListener(() => void activeTab().then((t) => post({ type: 'site', tabId: t })))

  void loadTheme(rt).then((t) => {
    local.theme = t
    applyTheme(doc, t)
    paint()
  })
  rt.storage.onChanged?.addListener((changes, area) => {
    if (area === 'local' && changes.theme) {
      local.theme = normalizeTheme(changes.theme.newValue)
      applyTheme(doc, local.theme)
      paint()
    }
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
