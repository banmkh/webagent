// MV3 service worker: the only place that holds the personal token and talks to the backend.
// It drives one agent loop per tab through the pure loop (loop.ts) and the content script, and
// renders the panel over a sender-checked port. It never uses tabs.query (only tabs.get on the
// loop's own tab) and never confirms a step on the user's behalf.
import { ApiError, AuthError, QuotaError, RateLimited, createApi, type Api, type AgentResult, type HistoryTurn } from './api'
import { isDeniedOrigin } from './denylist'
import { cut } from './text'
import { isVietnamese, REFUSAL_TEXT_VI, STOP_TEXT_VI } from './i18n'
import { initialState, persistable, recover, run, type Driver, type LoopEvent, type LoopState } from './loop'
import type { DomSnapshot } from '../../widget/src/dom-snapshot'
import { FEEDBACK_NOTE_MAX, type ChallengeInfo, type CsRequest, type CsResponse, type PanelCommand, type PanelState, type StopReason, type Turn } from './protocol'

const VERSION = __WEBAGENT_VERSION__
const LOAD_TIMEOUT_MS = 15000
const NAV_DETECT_POLLS = 15 // × 100 ms
const HISTORY_TURNS = 6
const FINAL_PAGE_TIMEOUT_MS = 4000

// ── storage helpers ───────────────────────────────────────────────────────────

interface AuthRecord {
  token: string
  kind: 'account' | 'guest'
  username: string | null
  token_id?: string
}

// Whose allow list applies: each WebAgent account (and each guest device token) has its own, so one
// account allowing a site never allows it for another account on the same Chrome profile.
export function accountKey(a: AuthRecord | null): string | null {
  if (!a) return null
  if (a.kind === 'account' && a.username) return `account:${a.username.toLowerCase()}`
  return `guest:${a.token_id || a.token.slice(0, 18)}`
}

async function siteGrants(): Promise<Record<string, string[]>> {
  const { siteGrants: g } = await chrome.storage.local.get('siteGrants')
  return g && typeof g === 'object' ? (g as Record<string, string[]>) : {}
}

export async function accountAllows(origin: string): Promise<boolean> {
  if (__WEBAGENT_BENCH_ORIGINS__.includes(origin)) return true // bench build: pre-granted test sites
  const key = accountKey(await getAuth())
  return !!key && ((await siteGrants())[key] ?? []).includes(origin)
}

async function allowForAccount(origin: string): Promise<void> {
  const key = accountKey(await getAuth())
  if (!key) return
  const all = await siteGrants()
  const list = new Set(all[key] ?? [])
  list.add(origin)
  await chrome.storage.local.set({ siteGrants: { ...all, [key]: [...list].slice(-500) } })
}

async function siteStatus(tabId: number | undefined): Promise<PanelState['site']> {
  if (typeof tabId !== 'number' || tabId < 0) return null
  let url = ''
  try {
    url = (await chrome.tabs.get(tabId)).url ?? ''
  } catch {
    return null
  }
  if (!/^https?:/.test(url)) return null
  const origin = originOf(url)
  const denied = isDeniedOrigin(origin, await allowOrigins())
  const chromeOk = await chrome.permissions.contains({ origins: [`${origin}/*`] })
  return {
    origin,
    denied,
    granted: !denied && chromeOk && (await accountAllows(origin)),
    readText: !(await pageTextOff()).includes(origin),
  }
}

let siteTab: number | undefined

// Await FIRST, then merge into the CURRENT panel. `panel = { ...panel, x: await f() }` spreads the
// panel as it was before the await and silently erased turns a concurrent command had added
// (a 'hello' racing a 'start' dropped the reply — found by the e2e smoke).
async function refreshSite(): Promise<void> {
  const site = await siteStatus(siteTab)
  panel = { ...panel, site }
}

async function getAuth(): Promise<AuthRecord | null> {
  const { auth } = await chrome.storage.local.get('auth')
  return (auth as AuthRecord) ?? null
}

export async function getBackend(): Promise<string> {
  const { backend } = await chrome.storage.local.get('backend')
  return (backend as string) || __WEBAGENT_DEFAULT_BACKEND__
}

// Local origins the user listed in the options page, plus (bench build only) the bench origins.
async function allowOrigins(): Promise<string[]> {
  const { allowOrigins: stored } = await chrome.storage.local.get('allowOrigins')
  return [...((stored as string[]) ?? []), ...__WEBAGENT_BENCH_ORIGINS__]
}

// Sites where the user turned page reading off (side panel toggle): structure only, no page text.
async function pageTextOff(): Promise<string[]> {
  const { pageTextOff: off } = await chrome.storage.local.get('pageTextOff')
  return Array.isArray(off) ? (off as string[]) : []
}

async function api(): Promise<Api> {
  return createApi({
    baseUrl: await getBackend(),
    getToken: async () => (await getAuth())?.token ?? null,
    version: VERSION,
  })
}

// ── panel state ───────────────────────────────────────────────────────────────

const ports = new Set<chrome.runtime.Port>()
let panel: PanelState = {
  auth: { kind: 'none' },
  connected: false,
  build: VERSION,
  busy: false,
  turns: [],
  card: null,
  handoff: null,
  grant: null,
  quota: null,
  error: null,
  history: null,
  backend: '',
  site: null,
}
let loop: LoopState = initialState()
let lastStart: { text: string; tabId: number; history: HistoryTurn[] } | null = null

function push(): void {
  for (const p of ports) p.postMessage({ type: 'state', state: panel })
  // The conversation survives a worker restart (session storage: cleared when the browser closes).
  void chrome.storage.session.set({ turns: panel.turns }).catch(() => undefined)
}

function say(turn: Turn): void {
  panel = { ...panel, turns: [...panel.turns, turn].slice(-200) }
}

const STOP_TEXT: Record<StopReason, string> = {
  done: '',
  step_limit: 'Stopped after 8 steps (step limit). The steps above are done — type “continue” to go on from this page.',
  no_effect: 'Stopped: the last two steps changed nothing on the page.',
  origin_left: 'Stopped: the page moved to another website.',
  origin_denied: 'WebAgent does not work on this kind of site (banking, health, government, sign-in or private network).',
  auth: 'Your session has expired. Please sign in again.',
  rate_limited: 'Too many requests right now. Please wait a minute.',
  quota: 'You have reached today’s limit.',
  persist_failed: 'Stopped: browser storage is full.',
  interrupted: 'The previous step was interrupted (the browser paused the extension). Please ask again.',
  navigation_timeout: 'Stopped: the page took too long to load.',
  not_granted: 'WebAgent needs your permission to work on this site.',
  network: 'Could not reach the WebAgent server.',
  cancelled: 'Cancelled.',
  page_changed: 'The page changed before the step could run. Please ask again.',
  refused: 'That step was refused for safety.',
}

const REFUSAL_TEXT: Record<string, string> = {
  ui_origin_denied: 'WebAgent does not work on this site.',
  ui_challenge_page: 'This page asks for human verification. Please complete it yourself.',
  ui_sensitive_field: 'This field needs you (password, card or code).',
  ui_level_refused: 'That action is blocked for the assistant on this site.',
  verification_failed: 'Wrong confirmation code.',
  verification_locked: 'Too many wrong codes — the step was cancelled. Please ask again.',
  ui_cross_origin: 'That link leads to another website, which the assistant will not open.',
  quota_exceeded: 'You have reached today’s limit.',
  unknown_action: 'I could not find a step for that on this page. Could you say it more precisely?',
  ui_invalid_step: 'I could not work out how to do that step on this page. Please do that part yourself, or ask in another way.',
  ui_slider_stuck: 'I could not move that slider. Please drag it yourself, then type "continue".',
}

// `vi`: the user's request was Vietnamese, so the fixed texts are too (server answers already are).
function describeResult(r: AgentResult | undefined, vi = false): string {
  if (!r) return ''
  if (typeof r.answer === 'string' && r.answer) return r.answer
  if (typeof r.question === 'string' && r.question) return r.question
  const code = typeof r.refusal_code === 'string' ? r.refusal_code : ''
  if (code) return (vi ? REFUSAL_TEXT_VI[code] : REFUSAL_TEXT[code]) ?? (vi ? `Bị từ chối (${code}).` : `Refused (${code}).`)
  return ''
}

function stopText(stop: StopReason, vi: boolean): string {
  return (vi ? STOP_TEXT_VI[stop] : '') || STOP_TEXT[stop]
}

function syncFromLoop(s: LoopState): void {
  const resting = ['CARD', 'PAUSE', 'END', 'STOPPED', 'IDLE'].includes(s.phase)
  panel = {
    ...panel,
    busy: !resting,
    card: s.phase === 'CARD' && s.card ? { ...s.card } : null,
    handoff: s.phase === 'PAUSE' && s.handoff ? s.handoff : null,
    grant: s.phase === 'STOPPED' && s.stop === 'not_granted' ? { origin: s.origin } : null,
  }
}

// ── driver ────────────────────────────────────────────────────────────────────

async function send(tabId: number, msg: CsRequest): Promise<CsResponse> {
  return (await chrome.tabs.sendMessage(tabId, msg, { frameId: 0 })) as CsResponse
}

async function inject(tabId: number, nonce: string): Promise<void> {
  await chrome.scripting.executeScript({ target: { tabId, frameIds: [0] }, files: ['content.js'] })
  const r = await send(tabId, { kind: 'init', nonce })
  if (!r.ok) throw new Error('content script refused init')
}

function originOf(url: string | undefined): string {
  try {
    return url ? new URL(url).origin : ''
  } catch {
    return ''
  }
}

// A navigated page is "loaded" for the agent once its DOM is parsed (readyState interactive), not
// at the window load event: real sites keep loading images for many seconds after the content is
// usable (books.toscrape took > 15 s to fire load). Resolves with the tab, or null on timeout.
export function waitForReady(
  tabId: number,
  timeoutMs: number,
  api: Pick<typeof chrome, 'tabs' | 'scripting'> = chrome,
  pollMs = 400,
): Promise<chrome.tabs.Tab | null> {
  return new Promise((resolve) => {
    let finished = false
    const done = (tab: chrome.tabs.Tab | null): void => {
      if (finished) return
      finished = true
      api.tabs.onUpdated.removeListener(listener)
      clearTimeout(timer)
      clearInterval(poll)
      resolve(tab)
    }
    const listener = (id: number, info: chrome.tabs.TabChangeInfo, tab: chrome.tabs.Tab): void => {
      if (id === tabId && info.status === 'complete') done(tab)
    }
    const probe = async (): Promise<void> => {
      try {
        const tab = await api.tabs.get(tabId)
        if (tab.status === 'complete') return done(tab)
        // A navigation still in flight: the OLD document may answer "complete" for the old URL,
        // and a snapshot taken now is lost when the new document replaces it ("page changed").
        if ((tab as chrome.tabs.Tab & { pendingUrl?: string }).pendingUrl) return
        if (!tab.url || !/^https?:/.test(tab.url)) return
        const [r] = await api.scripting.executeScript({
          target: { tabId, frameIds: [0] },
          injectImmediately: true,
          func: () => [document.readyState, location.href],
        })
        const [state, href] = (r?.result ?? []) as [string, string]
        if ((state === 'interactive' || state === 'complete') && href === tab.url) done(tab)
      } catch {
        /* mid-navigation: the old document is gone, the new one not committed yet — retry */
      }
    }
    const timer = setTimeout(() => done(null), timeoutMs)
    const poll = setInterval(() => void probe(), pollMs)
    api.tabs.onUpdated.addListener(listener)
    void probe()
  })
}

export function errorReason(err: unknown): StopReason {
  if (err instanceof AuthError) return 'auth'
  if (err instanceof QuotaError) return 'quota'
  if (err instanceof RateLimited) return 'rate_limited'
  if (err instanceof ApiError || err instanceof TypeError) return 'network' // HTTP error / fetch failed
  return 'page_changed' // the page or its content script went away mid-step
}

function driverFor(tabId: number, nonce: string, client: Api): Driver {
  let injected = false
  let stepUrl: string | undefined
  let fresh = false // the last step opened a page that has not been read yet
  const ensure = async (): Promise<void> => {
    if (!injected) {
      await inject(tabId, nonce)
      injected = true
    }
  }
  // A full page load replaces the document (and our content script) — detect it so the loop
  // re-injects instead of treating the dropped message channel as a failure.
  // The message channel can drop a moment BEFORE the tab reports the navigation, so poll briefly.
  const navigatedSince = async (before: string, polls = NAV_DETECT_POLLS): Promise<string | null> => {
    for (let i = 0; i < polls; i++) {
      const tab = await chrome.tabs.get(tabId)
      // pendingUrl: a navigation has started but the old document is still showing (slow server).
      const pending = (tab as chrome.tabs.Tab & { pendingUrl?: string }).pendingUrl
      if (tab.status === 'loading' || tab.url !== before || (pending && pending !== before)) return pending || tab.url || ''
      await new Promise((r) => setTimeout(r, 100))
    }
    return null
  }
  // The document the step was planned on was replaced while the server was thinking (a slow search
  // page). The step never reached the new one, so nothing ran: the loop reads the page again.
  const replaced = async (): Promise<{ ok: false; outcome: string; abort: string }> => {
    injected = false
    await waitForReady(tabId, LOAD_TIMEOUT_MS)
    return { ok: false, outcome: '', abort: 'page_changed' }
  }
  return {
    async precheck(origin) {
      // Allowed = Chrome's per-profile permission AND this account's own allow list.
      const granted = (await chrome.permissions.contains({ origins: [`${origin}/*`] })) && (await accountAllows(origin))
      return { denied: isDeniedOrigin(origin, await allowOrigins()), granted }
    },
    async snapshot(query) {
      const read = async (): Promise<{ payload: DomSnapshot; challenge: ChallengeInfo | null }> => {
        await ensure()
        const tab = await chrome.tabs.get(tabId)
        const pageText = !(await pageTextOff()).includes(originOf(tab.url))
        const r = await send(tabId, { kind: 'snapshot', nonce, query, pageText, fresh })
        if (!r.ok || r.kind !== 'snapshot') throw new Error('snapshot failed')
        fresh = false
        return { payload: r.payload, challenge: r.challenge }
      }
      try {
        return await read()
      } catch {
        // A late navigation took the document away while it was being read. Reading changes nothing,
        // so wait for the new page and read that one.
        injected = false
        if (!(await waitForReady(tabId, LOAD_TIMEOUT_MS))) throw new Error('snapshot failed')
        return await read()
      }
    },
    async exec(step) {
      const before = (await chrome.tabs.get(tabId)).url ?? ''
      stepUrl = before
      try {
        await ensure()
        const r = await send(tabId, { kind: 'exec', nonce, tool: step.tool, args: step.args, frozen: step.frozen })
        if (!r.ok && (r.error === 'no_snapshot' || r.error === 'bad_nonce')) return replaced()
        if (!r.ok || r.kind !== 'exec') throw new Error('exec failed')
        return r.result
      } catch (err) {
        if (/receiving end does not exist/i.test(String((err as Error)?.message))) return replaced()
        const nav = await navigatedSince(before)
        if (nav !== null) {
          injected = false
          return { navigated: nav }
        }
        throw err
      }
    },
    async settle(hint) {
      // Compare against the URL from BEFORE the step: a fast page may already have navigated and
      // finished loading by the time settle starts, leaving no content script to answer.
      const before = stepUrl ?? (await chrome.tabs.get(tabId)).url ?? ''
      try {
        const r = await send(tabId, { kind: 'settle', nonce, hint })
        if (!r.ok || r.kind !== 'settle') throw new Error('settle failed')
        if (r.effect === 'none') {
          // The page went quiet before a slow navigation even started to replace it: the old
          // document showed no change, yet Chrome is already loading the next page. Without this
          // the step read "(no visible change)" and the repeat guard stopped a working loop.
          const nav = await navigatedSince(before)
          if (nav !== null) {
            injected = false
            return { navigated: nav }
          }
        }
        if (r.effect === 'dom' || r.effect === 'value') {
          // Something changed (a suggestion list closed) and the next page is already on its way.
          const tab = (await chrome.tabs.get(tabId)) as chrome.tabs.Tab & { pendingUrl?: string }
          if (tab.status === 'loading' && tab.pendingUrl && tab.pendingUrl !== before) {
            injected = false
            return { navigated: tab.pendingUrl }
          }
        }
        fresh = r.effect === 'url'
        return { effect: r.effect, url: r.url }
      } catch (err) {
        const nav = await navigatedSince(before)
        if (nav !== null) {
          injected = false
          return { navigated: nav }
        }
        throw err
      }
    },
    async awaitLoad() {
      fresh = true
      let tab = await waitForReady(tabId, LOAD_TIMEOUT_MS)
      if (!tab) return null
      injected = false
      // The document is parsed, but many sites fetch their content after that. Wait for it, on the
      // same site only (another origin ends the loop and is never touched).
      if (originOf(tab.url) === originOf(stepUrl)) {
        try {
          await ensure()
          await send(tabId, { kind: 'arrive', nonce })
        } catch {
          // Replaced once more (a redirect): the snapshot step waits for the new document.
          injected = false
        }
        tab = await chrome.tabs.get(tabId)
      }
      return { origin: originOf(tab.url), url: tab.url ?? '' }
    },
    chat: (body, cid) => client.chat(body, cid),
    confirm: (planId, cid, code) => client.confirm(planId, cid, code),
    async persist(s) {
      await chrome.storage.session.set({ [`loop:${tabId}`]: persistable(s) })
    },
    emit(s) {
      loop = s
      syncFromLoop(s)
      push()
    },
    errorReason,
  }
}

// ── loop control ──────────────────────────────────────────────────────────────

function newId(): string {
  return crypto.randomUUID()
}

// What a 👍/👎 on this answer refers to: the loop (every step's cid is ext-<loopId>-s<k>), how it
// ended, and the site origin (never a path or the page itself).
function answerRef(s: LoopState): Pick<Turn, 'turnId' | 'outcome' | 'origin'> {
  if (!s.loopId) return {}
  const outcome = s.phase === 'STOPPED' ? s.stop ?? 'stopped' : String(s.result?.status ?? '')
  return { turnId: `ext-${s.loopId}`, outcome: /^[a-z_]{0,32}$/.test(outcome) ? outcome : '', origin: s.origin }
}

// Turns whose page-at-vote-time was already sent with a 👎 (the form's Send re-votes without it).
const pageSentFor = new Set<string>()

// The page as the user sees it while voting 👎: the same masked page model a chat step sends,
// only from the turn's own site, only where the agent may read (granted, not denied), else none.
async function finalPage(client: Api, turn: Turn): Promise<unknown> {
  try {
    // The tab the panel is showing; before the panel reports one, the tab the loop ran in.
    const tabId = siteTab ?? (loop.tabId >= 0 ? loop.tabId : undefined)
    const st = await siteStatus(tabId)
    if (!st || !st.granted || st.denied || !turn.origin || st.origin !== turn.origin || tabId === undefined) return undefined
    const d = driverFor(tabId, newId(), client)
    const snap = await Promise.race([d.snapshot(''), new Promise<null>((r) => setTimeout(() => r(null), FINAL_PAGE_TIMEOUT_MS))])
    return snap?.payload
  } catch {
    return undefined
  }
}

async function sendFeedback(cmd: Extract<PanelCommand, { type: 'feedback' }>): Promise<void> {
  const turn = panel.turns.find((t) => t.turnId === cmd.turnId)
  if (!turn) return
  try {
    const client = await api()
    const context = cmd.rating === 'down' && cmd.context === true
    const page = context && !pageSentFor.has(cmd.turnId) ? await finalPage(client, turn) : undefined
    await client.feedback({
      turn_id: cmd.turnId, rating: cmd.rating, reasons: [...cmd.reasons], note: cmd.note.slice(0, FEEDBACK_NOTE_MAX),
      origin: turn.origin ?? '', outcome: turn.outcome ?? '',
      ...(cmd.rating === 'down' ? { context } : {}),
      ...(page !== undefined ? { final_page: page } : {}),
    })
    if (page !== undefined) pageSentFor.add(cmd.turnId)
    panel = { ...panel, turns: panel.turns.map((t) => (t.turnId === cmd.turnId ? { ...t, feedback: cmd.rating } : t)) }
  } catch {
    panel = { ...panel, error: 'Could not send your feedback. Please try again.' }
  }
}

async function drive(event: LoopEvent): Promise<void> {
  const client = await api()
  const d = driverFor(loop.tabId >= 0 ? loop.tabId : (event as { tabId?: number }).tabId ?? -1, loop.nonce || (event as { nonce?: string }).nonce || '', client)
  const before = loop.toolResults.length
  const s = await run(loop, event, d)
  for (const r of s.toolResults.slice(before)) {
    if (r.tool_name !== 'user_handoff') say({ role: 'step', text: r.output.outcome })
  }
  if (s.phase === 'END' || s.phase === 'STOPPED' || s.phase === 'CARD' || s.phase === 'PAUSE') {
    const vi = isVietnamese(s.message || lastStart?.text || '')
    // A slider that would not move is the user's to drag: say that, not "the page changed".
    const stuck = s.result?.refusal_code === 'ui_slider_stuck'
    const text = s.phase === 'STOPPED' && s.stop && s.stop !== 'done' && !stuck ? stopText(s.stop, vi) || describeResult(s.result, vi) : describeResult(s.result, vi)
    if (s.phase !== 'CARD' && text) {
      const cites = Array.isArray(s.result?.citations) ? (s.result?.citations as Turn['citations']) : undefined
      say({ role: s.phase === 'STOPPED' ? 'system' : 'assistant', text, citations: cites, ...answerRef(s) })
    }
    if (s.phase === 'END' || s.phase === 'STOPPED') await refreshQuota(client)
  }
  syncFromLoop(s)
  push()
}

async function startLoop(text: string, tabId: number, runId?: string): Promise<void> {
  const tab = await chrome.tabs.get(tabId)
  const origin = originOf(tab.url)
  const history: HistoryTurn[] = panel.turns
    .filter((t) => t.role === 'user' || t.role === 'assistant')
    .slice(-HISTORY_TURNS)
    .map((t) => ({ role: t.role as 'user' | 'assistant', text: cut(t.text, 0, 400) }))
  lastStart = { text, tabId, history }
  say({ role: 'user', text })
  panel = { ...panel, error: null, grant: null }
  loop = initialState(tabId)
  ;(await api()).events([{ kind: 'message_sent', ts: Date.now(), data: { chars: text.length } }])
  // A bench run id becomes the loop id (correlation ids ext-<run_id>-s<k>); production ignores it.
  const loopId = import.meta.env.MODE === 'bench' && runId && /^[A-Za-z0-9_-]{1,40}$/.test(runId) ? runId : newId()
  await drive({ type: 'start', message: text, history, tabId, origin, loopId, nonce: newId() })
}

// ── auth ──────────────────────────────────────────────────────────────────────

async function refreshQuota(client?: Api): Promise<void> {
  if (!(await getAuth())) return
  try {
    const me = await (client ?? (await api())).me()
    panel = { ...panel, quota: me.quota }
  } catch (err) {
    if (err instanceof AuthError) await signOutLocal()
  }
}

async function signOutLocal(): Promise<void> {
  await chrome.storage.local.remove('auth')
  panel = { ...panel, auth: { kind: 'none' }, quota: null, history: null, grant: null }
  await refreshSite()
}

async function authenticate(fn: (a: Api) => Promise<{ token: string; token_id?: string; kind: 'account' | 'guest'; username: string | null; quota: PanelState['quota'] }>): Promise<void> {
  try {
    const r = await fn(await api())
    await chrome.storage.local.set({ auth: { token: r.token, kind: r.kind, username: r.username, token_id: r.token_id } satisfies AuthRecord })
    panel = {
      ...panel,
      auth: r.kind === 'account' ? { kind: 'account', username: r.username ?? '' } : { kind: 'guest' },
      quota: r.quota,
      error: null,
    }
    await refreshSite() // another account → its own allow list
  } catch (err) {
    const code = err instanceof Error && 'code' in err ? String((err as { code: string }).code) : 'network'
    panel = { ...panel, error: AUTH_ERRORS[code] ?? 'Could not reach the WebAgent server.' }
  }
}

const AUTH_ERRORS: Record<string, string> = {
  invalid_credentials: 'Wrong username or password.',
  rate_limited: 'Too many attempts. Please wait a few minutes.',
  signup_disabled: 'Registration is closed. Ask the administrator for an account.',
  invalid_invite: 'That invite code is not valid.',
  username_taken: 'That username is taken.',
  invalid_username: 'Username: 3-64 characters (a-z, 0-9, . _ @ + -).',
  invalid_password: 'Password: 8-128 characters, no spaces at the start or end.',
  guest_disabled: 'Guest access is off. Please sign in.',
}

async function syncAuth(): Promise<void> {
  const auth = await getAuth()
  const backend = await getBackend()
  const connected = await chrome.permissions.contains({ origins: [`${originOf(backend)}/*`] })
  panel = {
    ...panel,
    backend,
    connected,
    auth: !auth ? { kind: 'none' } : auth.kind === 'account' ? { kind: 'account', username: auth.username ?? '' } : { kind: 'guest' },
  }
}

// ── panel port ────────────────────────────────────────────────────────────────

export async function handle(cmd: PanelCommand): Promise<void> {
  switch (cmd.type) {
    case 'hello':
      if (!panel.turns.length) {
        const { turns } = await chrome.storage.session.get('turns')
        if (Array.isArray(turns)) panel = { ...panel, turns: turns as Turn[] }
      }
      await syncAuth()
      await refreshQuota()
      siteTab = cmd.tabId ?? siteTab
      await refreshSite()
      // A fresh worker (MV3 stops idle workers) picks the panel's tab loop back up from storage:
      // a card or handoff is shown again; a step that was in flight is reported as interrupted.
      if (loop.phase === 'IDLE' && typeof cmd.tabId === 'number' && cmd.tabId >= 0) {
        const s = await restore(cmd.tabId)
        if (s?.phase === 'STOPPED' && s.stop === 'interrupted') say({ role: 'system', text: stopText('interrupted', isVietnamese(s.message || '')) })
      }
      break
    case 'login':
      await authenticate((a) => a.login(cmd.username, cmd.password))
      break
    case 'register':
      await authenticate((a) => a.register(cmd.username, cmd.password, cmd.inviteCode))
      break
    case 'guest':
      await authenticate((a) => a.guest())
      break
    case 'logout':
      try {
        await (await api()).logout()
      } catch {
        /* the token may already be invalid */
      }
      await signOutLocal()
      break
    case 'history':
      try {
        const h = await (await api()).history()
        panel = { ...panel, history: h.turns.map((t) => ({ role: t.role === 'user' ? 'user' : 'assistant', text: t.text })) }
      } catch {
        panel = { ...panel, error: 'Could not load history.' }
      }
      break
    case 'feedback':
      await sendFeedback(cmd)
      break
    case 'clearHistory':
      await (await api()).clearHistory().catch(() => undefined)
      panel = { ...panel, history: [] }
      break
    case 'start':
      if (!(await getAuth())) {
        panel = { ...panel, error: 'Please sign in first.' }
        break
      }
      push()
      await startLoop(cmd.text, cmd.tabId, cmd.runId)
      return
    case 'site':
      siteTab = cmd.tabId
      await refreshSite()
      break
    case 'pageText': {
      const off = new Set(await pageTextOff())
      if (cmd.on) off.delete(cmd.origin)
      else off.add(cmd.origin)
      await chrome.storage.local.set({ pageTextOff: [...off] })
      await refreshSite()
      break
    }
    case 'granted':
      // The panel obtained Chrome's permission (user gesture); record THIS account's consent too.
      if (!(await getAuth()) || !(await chrome.permissions.contains({ origins: [`${cmd.origin}/*`] }))) break
      await allowForAccount(cmd.origin)
      panel = { ...panel, grant: null }
      await refreshSite()
      if (lastStart && cmd.origin === loop.origin) {
        panel = { ...panel, turns: panel.turns.slice(0, -2) } // drop the user turn + "needs permission" notice
        await startLoop(lastStart.text, lastStart.tabId)
        return
      }
      break
    case 'confirm':
      ;(await api()).events([{ kind: 'confirm_click', ts: Date.now(), data: {} }])
      await drive({ type: 'confirm', code: typeof cmd.code === 'string' ? cmd.code.slice(0, 16) : undefined })
      return
    case 'cancel':
      await drive({ type: 'cancel' })
      return
    case 'resume':
      await drive({ type: 'resume' })
      return
    case 'stop':
      await drive({ type: 'stop' })
      return
  }
  push()
}

// Only this extension's own panel page may drive the worker. The page URL is what proves it: web
// pages cannot connect at all (no externally_connectable) and a content script's sender URL is the
// web page's. The panel may also be open as a tab (bench, or the user opening it full-size).
export function trustedPort(port: Pick<chrome.runtime.Port, 'name' | 'sender'>, runtimeId: string): boolean {
  const url = port.sender?.url ?? ''
  return port.name === 'panel' && port.sender?.id === runtimeId && url.startsWith(`chrome-extension://${runtimeId}/sidepanel.html`)
}

if (typeof chrome !== 'undefined' && chrome.runtime?.onConnect) {
  chrome.runtime.onConnect.addListener((port) => {
    if (!trustedPort(port, chrome.runtime.id)) {
      port.disconnect()
      return
    }
    ports.add(port)
    port.onDisconnect.addListener(() => ports.delete(port))
    port.onMessage.addListener((cmd: PanelCommand) => {
      // Never fail silently: an unexpected error becomes a visible notice and the panel unblocks.
      handle(cmd).catch((err: unknown) => {
        console.error('[webagent] command failed:', cmd.type, err instanceof Error ? err.message : String(err))
        panel = { ...panel, busy: false, error: 'Something went wrong. Please try again.' }
        push()
      })
    })
  })
  chrome.sidePanel?.setPanelBehavior?.({ openPanelOnActionClick: true }).catch(() => undefined)
  // Options page changes (backend, sign-out on server change) reach open panels at once.
  chrome.storage?.onChanged?.addListener((_changes, area) => {
    if (area === 'local') void syncAuth().then(push)
  })
}

// Exposed for tests: rebuild state after a service-worker restart.
export async function restore(tabId: number): Promise<LoopState | null> {
  const key = `loop:${tabId}`
  const saved = (await chrome.storage.session.get(key))[key] as LoopState | undefined
  if (!saved) return null
  loop = recover(saved)
  syncFromLoop(loop)
  return loop
}
