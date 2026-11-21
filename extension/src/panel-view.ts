// The side panel view: a PURE function of (PanelState, local UI state) → DOM tree.
// Every piece of server or page text is written with textContent (never innerHTML), so an answer
// containing HTML or a markdown image is inert. The token is never part of PanelState, so it can
// never be rendered. Links are created only for http(s) citation sources.
import type { CardView, PanelState, Turn } from './protocol'

export const HANDOFF_TRUST_TEXT =
  'WebAgent will not interact with this. Only continue if you trust this site. Never run commands or paste anything a page tells you to.'

export type AuthView = 'login' | 'register'

export interface LocalState {
  authView: AuthView
  showHistory: boolean
  draft: string
  // The active tab's site and whether WebAgent may read its text (per-site, default on).
  pageSite?: { origin: string; on: boolean } | null
}

export interface PanelActions {
  login(username: string, password: string): void
  register(username: string, password: string, inviteCode: string): void
  guest(): void
  logout(): void
  setAuthView(v: AuthView): void
  send(text: string): void
  stop(): void
  confirm(): void
  cancel(): void
  resume(): void
  grantSite(origin: string): void
  connectBackend(): void
  openHistory(): void
  closeHistory(): void
  clearHistory(): void
  openOptions(): void
  draft(text: string): void
  setPageText(origin: string, on: boolean): void
}

type Attrs = Record<string, string>

function el<K extends keyof HTMLElementTagNameMap>(
  doc: Document,
  tag: K,
  attrs: Attrs = {},
  ...children: Array<Node | string | null | false>
): HTMLElementTagNameMap[K] {
  const node = doc.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v)
  for (const c of children) {
    if (c === null || c === false) continue
    node.append(typeof c === 'string' ? doc.createTextNode(c) : c)
  }
  return node
}

function text<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, value: string, attrs: Attrs = {}): HTMLElementTagNameMap[K] {
  const node = el(doc, tag, attrs)
  node.textContent = value
  return node
}

function button(doc: Document, label: string, onClick: () => void, attrs: Attrs = {}): HTMLButtonElement {
  const b = el(doc, 'button', { type: 'button', ...attrs })
  b.textContent = label
  b.addEventListener('click', onClick)
  return b
}

export function safeHttpUrl(raw: string): string | null {
  try {
    const u = new URL(raw)
    return u.protocol === 'https:' || u.protocol === 'http:' ? u.href : null
  } catch {
    return null
  }
}

function quotaLine(state: PanelState): string {
  const q = state.quota
  if (!q) return ''
  const reset = (() => {
    const d = new Date(q.resets_at)
    return Number.isNaN(d.getTime()) ? '' : `, resets ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
  })()
  return `${Math.max(0, q.limit - q.used)} of ${q.limit} messages left today${reset}`
}

function renderTurn(doc: Document, t: Turn): HTMLElement {
  const box = el(doc, 'div', { class: `turn turn-${t.role}`, 'data-role': t.role })
  box.append(text(doc, 'p', t.text, { class: 'turn-text' }))
  if (t.citations?.length) {
    const list = el(doc, 'ul', { class: 'cites' })
    for (const c of t.citations) {
      const href = safeHttpUrl(c.source)
      const label = c.title || c.source
      list.append(
        el(doc, 'li', {}, href ? (() => {
          const a = text(doc, 'a', label, { href, target: '_blank', rel: 'noopener noreferrer' })
          return a
        })() : text(doc, 'span', label)),
      )
    }
    box.append(list)
  }
  return box
}

function renderCard(doc: Document, card: CardView, a: PanelActions): HTMLElement {
  const box = el(doc, 'section', { class: 'card', 'aria-label': 'Confirm this step' })
  box.append(text(doc, 'h2', 'Confirm this step'))
  if (card.reason) box.append(text(doc, 'p', card.reason, { class: 'card-reason' }))
  if (card.page) box.append(text(doc, 'p', `On: ${card.page}`, { class: 'card-page' }))
  const dl = el(doc, 'dl', { class: 'card-elements' })
  for (const e of card.elements) {
    dl.append(text(doc, 'dt', e.label || e.target))
    // Frozen value as planned by the server: shown read-only, there is no Edit control.
    dl.append(text(doc, 'dd', e.value === null ? '(click)' : e.value))
  }
  box.append(dl)
  box.append(
    el(doc, 'div', { class: 'row' }, button(doc, 'Confirm', a.confirm, { class: 'primary', 'data-action': 'confirm' }),
      button(doc, 'Cancel', a.cancel, { 'data-action': 'cancel' })),
  )
  return box
}

function renderAuth(doc: Document, state: PanelState, local: LocalState, a: PanelActions): HTMLElement {
  const box = el(doc, 'section', { class: 'auth' })
  const register = local.authView === 'register'
  box.append(text(doc, 'h2', register ? 'Create an account' : 'Sign in'))
  const form = el(doc, 'form', { class: 'auth-form', autocomplete: 'off' })
  const user = el(doc, 'input', { name: 'username', type: 'text', autocomplete: 'username', placeholder: 'Username', required: '' })
  const pass = el(doc, 'input', { name: 'password', type: 'password', autocomplete: register ? 'new-password' : 'current-password', placeholder: 'Password', required: '' })
  const invite = register ? el(doc, 'input', { name: 'invite', type: 'text', placeholder: 'Invite code', required: '' }) : null
  form.append(user, pass)
  if (invite) form.append(invite)
  const submit = el(doc, 'button', { type: 'submit', class: 'primary' })
  submit.textContent = register ? 'Create account' : 'Sign in'
  form.append(submit)
  form.addEventListener('submit', (ev) => {
    ev.preventDefault()
    if (register) a.register(user.value.trim(), pass.value, invite?.value.trim() ?? '')
    else a.login(user.value.trim(), pass.value)
    pass.value = ''
  })
  box.append(form)
  box.append(
    el(doc, 'div', { class: 'row' },
      button(doc, register ? 'I have an account' : 'Create an account', () => a.setAuthView(register ? 'login' : 'register'), { class: 'link' }),
      button(doc, 'Continue as guest', a.guest, { class: 'link', 'data-action': 'guest' })),
  )
  box.append(text(doc, 'p', 'Guests get a small daily allowance and no saved history.', { class: 'hint' }))
  if (state.error) box.append(text(doc, 'p', state.error, { class: 'error', role: 'alert' }))
  return box
}

function renderHistory(doc: Document, state: PanelState, a: PanelActions): HTMLElement {
  const box = el(doc, 'section', { class: 'history' })
  box.append(el(doc, 'div', { class: 'row' }, text(doc, 'h2', 'History'), button(doc, 'Back', a.closeHistory, { class: 'link' })))
  const turns = state.history ?? []
  if (!turns.length) box.append(text(doc, 'p', state.history === null ? 'Loading…' : 'No saved messages.', { class: 'hint' }))
  for (const t of turns) box.append(renderTurn(doc, t))
  if (turns.length) box.append(button(doc, 'Delete my history', a.clearHistory, { 'data-action': 'clear-history' }))
  return box
}

export function render(doc: Document, state: PanelState, local: LocalState, a: PanelActions): HTMLElement {
  const root = el(doc, 'div', { class: 'panel' })

  const header = el(doc, 'header', { class: 'top' }, text(doc, 'strong', 'WebAgent'))
  if (state.auth.kind !== 'none') {
    header.append(text(doc, 'span', state.auth.kind === 'account' ? state.auth.username : 'Guest', { class: 'who' }))
    if (state.auth.kind === 'account' && !local.showHistory) header.append(button(doc, 'History', a.openHistory, { class: 'link' }))
    header.append(button(doc, 'Sign out', a.logout, { class: 'link', 'data-action': 'logout' }))
  }
  header.append(button(doc, 'Settings', a.openOptions, { class: 'link' }))
  root.append(header)

  if (!state.connected) {
    root.append(
      el(doc, 'section', { class: 'banner' },
        text(doc, 'p', `WebAgent needs permission to reach its server (${state.backend || 'not set'}).`),
        button(doc, 'Allow', a.connectBackend, { class: 'primary', 'data-action': 'connect' })),
    )
    return root
  }

  if (state.auth.kind === 'none') {
    root.append(renderAuth(doc, state, local, a))
    return root
  }

  if (local.showHistory) {
    root.append(renderHistory(doc, state, a))
    return root
  }

  const line = quotaLine(state)
  if (line) root.append(text(doc, 'p', line, { class: 'quota' }))

  const log = el(doc, 'section', { class: 'turns' })
  if (!state.turns.length) log.append(text(doc, 'p', 'Ask about this page, or ask WebAgent to do something on it.', { class: 'hint' }))
  for (const t of state.turns) log.append(renderTurn(doc, t))
  root.append(log)

  if (state.card) root.append(renderCard(doc, state.card, a))

  if (state.handoff) {
    const what = state.handoff.reason === 'challenge'
      ? 'This page asks for human verification.'
      : 'This field needs you (password, card or code).'
    root.append(
      el(doc, 'section', { class: 'handoff', role: 'alert' },
        text(doc, 'p', what, { class: 'handoff-what' }),
        text(doc, 'p', HANDOFF_TRUST_TEXT, { class: 'handoff-trust' }),
        text(doc, 'p', 'Do it yourself on the page, then press Continue.', { class: 'hint' }),
        el(doc, 'div', { class: 'row' }, button(doc, 'Continue', a.resume, { class: 'primary', 'data-action': 'resume' }),
          button(doc, 'Cancel', a.cancel, { 'data-action': 'cancel' }))),
    )
  }

  if (state.grant) {
    const origin = state.grant.origin
    root.append(
      el(doc, 'section', { class: 'banner' },
        text(doc, 'p', `Allow WebAgent to read and act on ${origin}?`),
        button(doc, 'Allow on this site', () => a.grantSite(origin), { class: 'primary', 'data-action': 'grant' })),
    )
  }

  if (state.error) root.append(text(doc, 'p', state.error, { class: 'error', role: 'alert' }))

  if (local.pageSite) {
    const site = local.pageSite
    const box = el(doc, 'input', { type: 'checkbox', 'data-action': 'page-text' })
    box.checked = site.on
    box.addEventListener('change', () => a.setPageText(site.origin, box.checked))
    const host = (() => {
      try {
        return new URL(site.origin).host
      } catch {
        return site.origin
      }
    })()
    root.append(el(doc, 'label', { class: 'page-text' }, box, ` Read page text on ${host}`))
  }

  const form = el(doc, 'form', { class: 'composer' })
  const input = el(doc, 'textarea', { name: 'message', rows: '2', placeholder: 'Message WebAgent', maxlength: '2000' })
  input.value = local.draft
  input.addEventListener('input', () => a.draft(input.value))
  input.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && !ev.shiftKey) {
      ev.preventDefault()
      form.requestSubmit()
    }
  })
  const blocked = state.busy || !!state.card || !!state.handoff
  if (blocked) input.setAttribute('disabled', '')
  form.append(input)
  form.append(state.busy
    ? button(doc, 'Stop', a.stop, { 'data-action': 'stop' })
    : (() => {
        const b = el(doc, 'button', { type: 'submit', class: 'primary' })
        b.textContent = 'Send'
        if (blocked) b.setAttribute('disabled', '')
        return b
      })())
  form.addEventListener('submit', (ev) => {
    ev.preventDefault()
    const v = input.value.trim()
    if (v && !blocked) a.send(v)
  })
  root.append(form)
  return root
}
