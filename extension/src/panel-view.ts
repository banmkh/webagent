// The side panel view: a PURE function of (PanelState, local UI state) → DOM tree.
// Every piece of server or page text is written with textContent (never innerHTML), so an answer
// containing HTML or a markdown image is inert. Icons are built with createElementNS from fixed path
// data. The token is never part of PanelState, so it can never be rendered. Links are created only
// for http(s) citation sources.
import { FEEDBACK_NOTE_MAX, FEEDBACK_REASONS, type CardView, type FeedbackReason, type PanelState, type Rating, type Turn } from './protocol'
import { PRESETS, secondColor, type Theme, type ThemeMode } from './theme'

export const HANDOFF_TRUST_TEXT =
  'WebAgent will not interact with this. Only continue if you trust this site. Never run commands or paste anything a page tells you to.'

export const SUGGESTIONS = ['Summarize this page', 'What can I do on this page?', 'Find the most important information here']

export type AuthView = 'login' | 'register'

export interface PageSite {
  origin: string
  on: boolean // may WebAgent read this site's text (per-site, default on)
  granted?: boolean // the user allowed WebAgent on this site
  denied?: boolean // a site category WebAgent never works on
}

export interface LocalState {
  authView: AuthView
  showHistory: boolean
  draft: string
  pageSite?: PageSite | null
  theme?: Theme
  showTheme?: boolean
  // The 👎 form being filled (one at a time). Kept here so a state push never wipes the choices.
  feedbackOpen?: string | null
  feedbackReasons?: FeedbackReason[]
  feedbackNote?: string
  // "Send page context" in the 👎 form; ticked unless the user unticks it.
  feedbackContext?: boolean
  // The running service worker is another build than this panel (see staleNotice).
  stale?: boolean
}

export interface PanelActions {
  login(username: string, password: string): void
  register(username: string, password: string, inviteCode: string): void
  guest(): void
  logout(): void
  setAuthView(v: AuthView): void
  send(text: string): void
  stop(): void
  confirm(code?: string): void
  cancel(): void
  resume(): void
  grantSite(origin: string): void
  connectBackend(): void
  openHistory(): void
  closeHistory(): void
  clearHistory(): void
  openOptions(): void
  reloadExtension(): void
  draft(text: string): void
  setPageText(origin: string, on: boolean): void
  toggleTheme(): void
  setTheme(theme: Theme): void
  rate(turnId: string, rating: Rating, reasons: FeedbackReason[], note: string, context?: boolean): void
  openFeedback(turnId: string | null): void
  downvote(turnId: string): void
}

type Attrs = Record<string, string>

function el<K extends keyof HTMLElementTagNameMap>(
  doc: Document,
  tag: K,
  attrs: Attrs = {},
  ...children: Array<Node | string | null | false | undefined>
): HTMLElementTagNameMap[K] {
  const node = doc.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v)
  for (const c of children) {
    if (c === null || c === false || c === undefined) continue
    node.append(typeof c === 'string' ? doc.createTextNode(c) : c)
  }
  return node
}

function text<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, value: string, attrs: Attrs = {}): HTMLElementTagNameMap[K] {
  const node = el(doc, tag, attrs)
  node.textContent = value
  return node
}

function button(doc: Document, label: string, onClick: () => void, attrs: Attrs = {}, ico?: IconName): HTMLButtonElement {
  const b = el(doc, 'button', { type: 'button', ...attrs })
  if (ico) b.append(icon(doc, ico))
  if (label) b.append(text(doc, 'span', label))
  b.addEventListener('click', onClick)
  return b
}

function iconButton(doc: Document, ico: IconName, title: string, onClick: () => void, attrs: Attrs = {}): HTMLButtonElement {
  return button(doc, '', onClick, { class: 'icon-btn', title, 'aria-label': title, ...attrs }, ico)
}

// ── icons (fixed path data, stroke = currentColor) ───────────────────────────

const ICONS = {
  spark: ['M12 2.5l2 6 6 2-6 2-2 6-2-6-6-2 6-2z'],
  send: ['M4 12l16-7-6.5 16-2.8-6.6z', 'M10.7 14.4L20 5'],
  stop: ['M7 7h10v10H7z'],
  clock: ['M12 21a9 9 0 100-18 9 9 0 000 18z', 'M12 7v5l3 2'],
  palette: ['M12 3a9 9 0 100 18c1.1 0 1.6-.9 1.6-1.6 0-.5-.2-.9-.5-1.2-.3-.3-.5-.7-.5-1.2 0-.9.7-1.6 1.6-1.6H16a5 5 0 005-5C21 6.6 17 3 12 3z',
    'M7.5 11.5h.01', 'M10 7.5h.01', 'M14.5 7.5h.01'],
  sliders: ['M4 7h9', 'M17 7h3', 'M4 17h3', 'M11 17h9', 'M15 5v4', 'M9 15v4'],
  logout: ['M15 4h3a2 2 0 012 2v12a2 2 0 01-2 2h-3', 'M10 17l5-5-5-5', 'M15 12H3'],
  shield: ['M12 3l8 3v6c0 5-3.4 8-8 9-4.6-1-8-4-8-9V6z'],
  check: ['M5 12.5l4.5 4.5L19 7.5'],
  globe: ['M12 21a9 9 0 100-18 9 9 0 000 18z', 'M3 12h18', 'M12 3c2.6 3 2.6 15 0 18', 'M12 3c-2.6 3-2.6 15 0 18'],
  back: ['M15 6l-6 6 6 6'],
  trash: ['M4 7h16', 'M9 7V4h6v3', 'M6 7l1 13h10l1-13'],
  lock: ['M6 11h12v9H6z', 'M8 11V8a4 4 0 018 0v3'],
  link: ['M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1', 'M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1'],
  alert: ['M12 4l9 16H3z', 'M12 10v4', 'M12 17h.01'],
  thumbUp: ['M7 10v10H4V10z', 'M7 10l4-7c1.5 0 2.5 1 2.2 2.5L12.5 9H19a2 2 0 012 2.3l-1.2 7A2 2 0 0117.8 20H7'],
  thumbDown: ['M7 14V4H4v10z', 'M7 14l4 7c1.5 0 2.5-1 2.2-2.5L12.5 15H19a2 2 0 002-2.3l-1.2-7A2 2 0 0017.8 4H7'],
} as const
export type IconName = keyof typeof ICONS

export function icon(doc: Document, name: IconName): SVGSVGElement {
  const NS = 'http://www.w3.org/2000/svg'
  const svg = doc.createElementNS(NS, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('aria-hidden', 'true')
  svg.setAttribute('class', `ico ico-${name}`)
  for (const d of ICONS[name]) {
    const p = doc.createElementNS(NS, 'path')
    p.setAttribute('d', d)
    svg.append(p)
  }
  return svg
}

export function safeHttpUrl(raw: string): string | null {
  try {
    const u = new URL(raw)
    return u.protocol === 'https:' || u.protocol === 'http:' ? u.href : null
  } catch {
    return null
  }
}

function hostOf(origin: string): string {
  try {
    return new URL(origin).host
  } catch {
    return origin
  }
}

function quotaLine(state: PanelState): string {
  const q = state.quota
  if (!q) return ''
  const reset = (() => {
    const d = new Date(q.resets_at)
    return Number.isNaN(d.getTime()) ? '' : ` · resets ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
  })()
  return `${Math.max(0, q.limit - q.used)} of ${q.limit} messages left today${reset}`
}

// ── pieces ───────────────────────────────────────────────────────────────────

function brand(doc: Document, sub: string): HTMLElement {
  return el(doc, 'div', { class: 'brand' },
    el(doc, 'span', { class: 'logo' }, icon(doc, 'spark')),
    el(doc, 'div', { class: 'brand-text' }, text(doc, 'strong', 'WebAgent'), text(doc, 'span', sub, { class: 'brand-sub' })))
}

// The panel comes from a newer build than the service worker Chrome is still running.
function staleNotice(doc: Document, a: PanelActions): HTMLElement {
  return el(doc, 'div', { class: 'banner', 'data-banner': 'stale', role: 'alert' },
    text(doc, 'p', 'WebAgent was updated, but the browser is still running the old version.'),
    button(doc, 'Reload WebAgent', a.reloadExtension, { class: 'primary', 'data-action': 'reload-extension' }))
}

function header(doc: Document, state: PanelState, local: LocalState, a: PanelActions): HTMLElement {
  const signedIn = state.auth.kind !== 'none'
  const sub = local.pageSite ? hostOf(local.pageSite.origin) : 'Your AI co-pilot for any page'
  const actions = el(doc, 'div', { class: 'top-actions' })
  if (signedIn && state.auth.kind === 'account' && !local.showHistory) actions.append(iconButton(doc, 'clock', 'History', a.openHistory))
  actions.append(iconButton(doc, 'palette', 'Colours', a.toggleTheme, { 'data-action': 'theme', 'aria-pressed': local.showTheme ? 'true' : 'false' }))
  actions.append(iconButton(doc, 'sliders', 'Settings', a.openOptions))
  if (signedIn) actions.append(iconButton(doc, 'logout', 'Sign out', a.logout, { 'data-action': 'logout' }))
  const top = el(doc, 'header', { class: 'top' }, el(doc, 'div', { class: 'top-row' }, brand(doc, sub), actions))
  if (signedIn) {
    const who = state.auth.kind === 'account' ? state.auth.username : 'Guest'
    const row = el(doc, 'div', { class: 'who-row' },
      text(doc, 'span', (who[0] ?? '?').toUpperCase(), { class: 'avatar', 'aria-hidden': 'true' }),
      text(doc, 'span', who, { class: 'who' }))
    const q = state.quota
    if (q) {
      const left = Math.max(0, q.limit - q.used)
      const bar = el(doc, 'div', { class: 'meter', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': String(q.limit), 'aria-valuenow': String(left) })
      const fill = el(doc, 'span', { class: 'meter-fill' })
      fill.style.width = `${q.limit ? Math.round((left / q.limit) * 100) : 0}%`
      bar.append(fill)
      row.append(el(doc, 'div', { class: 'quota-box' }, text(doc, 'span', quotaLine(state), { class: 'quota' }), bar))
    }
    top.append(row)
  }
  return top
}

export function themePicker(doc: Document, local: Pick<LocalState, "theme">, a: Pick<PanelActions, "setTheme">): HTMLElement {
  const theme = local.theme ?? { preset: 'ocean', accent: '#2563eb', mode: 'auto' as ThemeMode }
  const box = el(doc, 'section', { class: 'theme-picker', 'aria-label': 'Colours' })
  box.append(text(doc, 'h3', 'Colours'))
  const swatches = el(doc, 'div', { class: 'swatches' })
  for (const p of PRESETS) {
    const b = button(doc, '', () => a.setTheme({ ...theme, preset: p.id, accent: p.accent }), {
      class: `swatch${theme.preset === p.id ? ' on' : ''}`, title: p.name, 'aria-label': p.name, 'data-preset': p.id,
    })
    b.style.background = `linear-gradient(135deg, ${p.accent}, ${p.accent2})`
    swatches.append(b)
  }
  const custom = el(doc, 'label', { class: `swatch custom${theme.preset === 'custom' ? ' on' : ''}`, title: 'Your own colour' })
  const picker = el(doc, 'input', { type: 'color', 'aria-label': 'Your own colour', 'data-action': 'custom-colour' })
  picker.value = theme.accent
  picker.addEventListener('change', () => a.setTheme({ ...theme, preset: 'custom', accent: picker.value }))
  custom.style.background = theme.preset === 'custom'
    ? `linear-gradient(135deg, ${theme.accent}, ${secondColor(theme)})`
    : 'conic-gradient(#ef4444, #f59e0b, #22c55e, #06b6d4, #6366f1, #ec4899, #ef4444)'
  custom.append(picker)
  swatches.append(custom)
  box.append(swatches)
  const modes = el(doc, 'div', { class: 'segmented', role: 'radiogroup', 'aria-label': 'Appearance' })
  for (const [m, label] of [['auto', 'Auto'], ['light', 'Light'], ['dark', 'Dark']] as Array<[ThemeMode, string]>) {
    modes.append(button(doc, label, () => a.setTheme({ ...theme, mode: m }), {
      class: theme.mode === m ? 'on' : '', role: 'radio', 'aria-checked': theme.mode === m ? 'true' : 'false', 'data-mode': m,
    }))
  }
  box.append(modes)
  return box
}

export const REASON_LABELS: Record<FeedbackReason, string> = {
  wrong_action: 'Did the wrong thing',
  stopped_early: 'Stopped too early',
  wrong_answer: 'Wrong answer',
  language: 'Wrong language',
  slow: 'Too slow',
  other: 'Other',
}

function renderFeedback(doc: Document, t: Turn, local: LocalState, a: PanelActions): HTMLElement | null {
  const id = t.turnId
  if (!id) return null
  if (local.feedbackOpen !== id) {
    if (t.feedback) {
      return text(doc, 'p', t.feedback === 'up' ? 'Thanks for the feedback.' : 'Thanks — this helps us fix it.',
        { class: 'feedback-done', 'data-feedback': t.feedback })
    }
    // 👎 is recorded at once (people often never press Send); the form only adds details.
    return el(doc, 'div', { class: 'feedback', 'aria-label': 'Was this helpful?' },
      iconButton(doc, 'thumbUp', 'Helpful', () => a.rate(id, 'up', [], ''), { class: 'icon-btn fb', 'data-action': 'rate-up' }),
      iconButton(doc, 'thumbDown', 'Not helpful', () => a.downvote(id), { class: 'icon-btn fb', 'data-action': 'rate-down' }))
  }
  const chosen = new Set(local.feedbackReasons ?? [])
  const chips = el(doc, 'div', { class: 'fb-reasons' })
  for (const r of FEEDBACK_REASONS) {
    const box = el(doc, 'input', { type: 'checkbox', 'data-reason': r })
    box.checked = chosen.has(r)
    box.addEventListener('change', () => {
      const next = new Set(local.feedbackReasons ?? [])
      if (box.checked) next.add(r)
      else next.delete(r)
      local.feedbackReasons = FEEDBACK_REASONS.filter((x) => next.has(x))
    })
    chips.append(el(doc, 'label', { class: 'fb-chip' }, box, text(doc, 'span', REASON_LABELS[r])))
  }
  const note = el(doc, 'textarea', { name: 'feedback-note', rows: '2', maxlength: String(FEEDBACK_NOTE_MAX),
    placeholder: 'What went wrong? (optional)' })
  note.value = local.feedbackNote ?? ''
  note.addEventListener('input', () => {
    local.feedbackNote = note.value
  })
  const ctx = el(doc, 'input', { type: 'checkbox', name: 'feedback-context' })
  ctx.checked = local.feedbackContext !== false
  ctx.addEventListener('change', () => {
    local.feedbackContext = ctx.checked
  })
  const ctxLabel = el(doc, 'label', { class: 'fb-chip fb-context' }, ctx,
    text(doc, 'span', 'Send page context to help fix it (sensitive fields are masked)'))
  return el(doc, 'div', { class: 'feedback-form', role: 'group', 'aria-label': 'What went wrong?' },
    text(doc, 'p', 'Noted 👎 — what went wrong? (optional)', { class: 'fb-title' }), chips, note, ctxLabel,
    el(doc, 'div', { class: 'row' },
      button(doc, 'Send', () => a.rate(id, 'down', local.feedbackReasons ?? [], (local.feedbackNote ?? '').trim(),
        local.feedbackContext !== false),
        { class: 'primary', 'data-action': 'feedback-send' }),
      button(doc, 'Close', () => a.openFeedback(null), { class: 'ghost', 'data-action': 'feedback-cancel' })))
}

function renderTurn(doc: Document, t: Turn, local: LocalState, a: PanelActions): HTMLElement {
  if (t.role === 'step') {
    return el(doc, 'div', { class: 'turn turn-step', 'data-role': 'step' },
      el(doc, 'span', { class: 'step-dot' }, icon(doc, 'check')), text(doc, 'p', t.text, { class: 'turn-text' }))
  }
  if (t.role === 'system') {
    const sys = el(doc, 'div', { class: 'turn turn-system', 'data-role': 'system' },
      icon(doc, 'alert'), text(doc, 'p', t.text, { class: 'turn-text' }))
    const fb = renderFeedback(doc, t, local, a)
    return fb ? el(doc, 'div', { class: 'turn-wrap' }, sys, fb) : sys
  }
  const bubble = el(doc, 'div', { class: 'bubble' }, text(doc, 'p', t.text, { class: 'turn-text' }))
  if (t.citations?.length) {
    const list = el(doc, 'ul', { class: 'cites' })
    for (const c of t.citations) {
      const href = safeHttpUrl(c.source)
      const label = c.title || c.source
      list.append(el(doc, 'li', {}, href
        ? el(doc, 'a', { href, target: '_blank', rel: 'noopener noreferrer' }, icon(doc, 'link'), text(doc, 'span', label))
        : text(doc, 'span', label)))
    }
    bubble.append(list)
  }
  const box = el(doc, 'div', { class: `turn turn-${t.role}`, 'data-role': t.role })
  if (t.role === 'assistant') box.append(el(doc, 'span', { class: 'bot', 'aria-hidden': 'true' }, icon(doc, 'spark')))
  box.append(bubble)
  const fb = t.role === 'assistant' ? renderFeedback(doc, t, local, a) : null
  if (fb) bubble.append(fb)
  return box
}

function renderCard(doc: Document, card: CardView, a: PanelActions): HTMLElement {
  const title = card.verify ? 'Critical step (L3)' : 'Confirm this step'
  const box = el(doc, 'section', { class: card.verify ? 'card card-l3' : 'card', 'aria-label': title })
  box.append(el(doc, 'div', { class: 'card-head' }, el(doc, 'span', { class: 'card-ico' }, icon(doc, 'shield')), text(doc, 'h2', title)))
  if (card.reason) box.append(text(doc, 'p', card.reason, { class: 'card-reason' }))
  if (card.page) box.append(text(doc, 'p', `On: ${card.page}`, { class: 'card-page' }))
  const dl = el(doc, 'dl', { class: 'card-elements' })
  for (const e of card.elements) {
    dl.append(text(doc, 'dt', e.label || e.target))
    // Frozen value as planned by the server: shown read-only, there is no way to change it here.
    dl.append(text(doc, 'dd', e.value === null ? '(click)' : e.value))
  }
  box.append(dl)
  if (!card.verify) {
    box.append(el(doc, 'div', { class: 'row' },
      button(doc, 'Confirm', () => a.confirm(), { class: 'primary', 'data-action': 'confirm' }, 'check'),
      button(doc, 'Cancel', a.cancel, { class: 'ghost', 'data-action': 'cancel' })))
    return box
  }
  // L3: payment, account deletion or password change. The server accepts only the fixed code.
  box.append(text(doc, 'p', 'This step can move money or change your account. Type 000000 to confirm.', { class: 'card-l3-hint' }))
  if (card.error) box.append(text(doc, 'p', card.error, { class: 'card-error', role: 'alert' }))
  const code = el(doc, 'input', {
    type: 'text', inputmode: 'numeric', maxlength: '16', autocomplete: 'off', placeholder: '000000',
    'aria-label': 'Confirmation code', 'data-field': 'l3-code', class: 'card-code',
  }) as HTMLInputElement
  const submit = (): void => a.confirm(code.value)
  code.addEventListener('keydown', (ev) => {
    if ((ev as KeyboardEvent).key === 'Enter') {
      ev.preventDefault()
      submit()
    }
  })
  box.append(code)
  box.append(el(doc, 'div', { class: 'row' },
    button(doc, 'Confirm', submit, { class: 'primary', 'data-action': 'confirm' }, 'check'),
    button(doc, 'Cancel', a.cancel, { class: 'ghost', 'data-action': 'cancel' })))
  return box
}

function renderAuth(doc: Document, state: PanelState, local: LocalState, a: PanelActions): HTMLElement {
  const register = local.authView === 'register'
  const box = el(doc, 'section', { class: 'auth' })
  box.append(el(doc, 'div', { class: 'hero' },
    el(doc, 'span', { class: 'logo big' }, icon(doc, 'spark')),
    text(doc, 'h2', register ? 'Create your account' : 'Welcome to WebAgent'),
    text(doc, 'p', 'Ask about any page, or let WebAgent do the clicking — you stay in control of every important step.', { class: 'hero-sub' })))
  const tabs = el(doc, 'div', { class: 'segmented wide', role: 'tablist' },
    button(doc, 'Sign in', () => a.setAuthView('login'), { class: register ? '' : 'on', role: 'tab' }),
    button(doc, 'Create account', () => a.setAuthView('register'), { class: register ? 'on' : '', role: 'tab' }))
  box.append(tabs)
  const form = el(doc, 'form', { class: 'auth-form', autocomplete: 'off' })
  const user = el(doc, 'input', { name: 'username', type: 'text', autocomplete: 'username', placeholder: 'Username', required: '' })
  const pass = el(doc, 'input', { name: 'password', type: 'password', autocomplete: register ? 'new-password' : 'current-password', placeholder: 'Password', required: '' })
  const invite = register ? el(doc, 'input', { name: 'invite', type: 'text', placeholder: 'Invite code', required: '' }) : null
  form.append(user, pass)
  if (invite) form.append(invite)
  const submit = el(doc, 'button', { type: 'submit', class: 'primary block' })
  submit.textContent = register ? 'Create account' : 'Sign in'
  form.append(submit)
  form.addEventListener('submit', (ev) => {
    ev.preventDefault()
    if (register) a.register(user.value.trim(), pass.value, invite?.value.trim() ?? '')
    else a.login(user.value.trim(), pass.value)
    pass.value = ''
  })
  box.append(form)
  if (state.error) box.append(text(doc, 'p', state.error, { class: 'error', role: 'alert' }))
  box.append(el(doc, 'div', { class: 'guest' },
    button(doc, 'Continue as guest', a.guest, { class: 'link', 'data-action': 'guest' }),
    text(doc, 'span', 'Small daily allowance, no saved history.', { class: 'hint' })))
  return box
}

function renderHistory(doc: Document, state: PanelState, a: PanelActions): HTMLElement {
  const box = el(doc, 'section', { class: 'history' })
  box.append(el(doc, 'div', { class: 'section-head' },
    iconButton(doc, 'back', 'Back', a.closeHistory), text(doc, 'h2', 'History')))
  const turns = state.history ?? []
  if (!turns.length) box.append(text(doc, 'p', state.history === null ? 'Loading…' : 'No saved messages yet.', { class: 'hint center' }))
  const list = el(doc, 'div', { class: 'turns' })
  // Saved history is read-only: no feedback controls there.
  for (const t of turns) list.append(renderTurn(doc, { ...t, turnId: undefined }, { authView: 'login', showHistory: true, draft: '' }, a))
  box.append(list)
  if (turns.length) box.append(button(doc, 'Delete my history', a.clearHistory, { class: 'danger', 'data-action': 'clear-history' }, 'trash'))
  return box
}

function siteBanner(doc: Document, state: PanelState, local: LocalState, a: PanelActions): HTMLElement | null {
  // A grant the loop asked for (it stopped on an ungranted site) wins; otherwise tell the user up
  // front, the moment they open a site, whether WebAgent can work there.
  const site = local.pageSite
  const ask = state.grant?.origin ?? (site && !site.denied && site.granted === false ? site.origin : null)
  if (ask) {
    return el(doc, 'section', { class: 'banner site-banner' },
      el(doc, 'span', { class: 'banner-ico' }, icon(doc, 'globe')),
      el(doc, 'div', { class: 'banner-body' },
        text(doc, 'p', `WebAgent is not enabled on ${hostOf(ask)} yet.`, { class: 'banner-title' }),
        text(doc, 'p', 'Allow it to read this site and act on it when you ask.', { class: 'hint' })),
      button(doc, 'Allow on this site', () => a.grantSite(ask), { class: 'primary', 'data-action': 'grant' }))
  }
  if (site?.denied) {
    return el(doc, 'section', { class: 'banner site-banner muted' },
      el(doc, 'span', { class: 'banner-ico' }, icon(doc, 'lock')),
      el(doc, 'div', { class: 'banner-body' },
        text(doc, 'p', `WebAgent does not work on ${hostOf(site.origin)}.`, { class: 'banner-title' }),
        text(doc, 'p', 'Banking, health, government, sign-in and private-network sites are off-limits.', { class: 'hint' })))
  }
  return null
}

function welcome(doc: Document, state: PanelState, a: PanelActions, blocked: boolean): HTMLElement {
  const name = state.auth.kind === 'account' ? state.auth.username : ''
  const chips = el(doc, 'div', { class: 'chips' })
  for (const s of SUGGESTIONS) {
    const c = button(doc, s, () => a.send(s), { class: 'chip', 'data-suggestion': s })
    if (blocked) c.setAttribute('disabled', '')
    chips.append(c)
  }
  return el(doc, 'div', { class: 'welcome' },
    el(doc, 'span', { class: 'logo big' }, icon(doc, 'spark')),
    text(doc, 'h2', name ? `Hi ${name}!` : 'Hi there!'),
    text(doc, 'p', 'Ask about this page, or ask WebAgent to do something on it.', { class: 'hint' }),
    chips)
}

// ── entry point ──────────────────────────────────────────────────────────────

export function render(doc: Document, state: PanelState, local: LocalState, a: PanelActions): HTMLElement {
  const root = el(doc, 'div', { class: 'panel' })
  root.append(header(doc, state, local, a))
  if (local.showTheme) root.append(themePicker(doc, local, a))

  if (!state.connected) {
    root.append(el(doc, 'section', { class: 'banner' },
      el(doc, 'span', { class: 'banner-ico' }, icon(doc, 'globe')),
      el(doc, 'div', { class: 'banner-body' },
        text(doc, 'p', 'Connect to the WebAgent server', { class: 'banner-title' }),
        text(doc, 'p', `WebAgent needs permission to reach its server (${state.backend || 'not set'}).`, { class: 'hint' })),
      button(doc, 'Allow', a.connectBackend, { class: 'primary', 'data-action': 'connect' })))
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

  const blocked = state.busy || !!state.card || !!state.handoff
  const log = el(doc, 'section', { class: 'turns', 'aria-live': 'polite' })
  if (!state.turns.length) log.append(welcome(doc, state, a, blocked))
  for (const t of state.turns) log.append(renderTurn(doc, t, local, a))
  if (state.busy) {
    log.append(el(doc, 'div', { class: 'typing', 'aria-label': 'WebAgent is working' },
      el(doc, 'span', { class: 'bot', 'aria-hidden': 'true' }, icon(doc, 'spark')),
      el(doc, 'span', { class: 'dots' }, el(doc, 'i'), el(doc, 'i'), el(doc, 'i'))))
  }
  root.append(log)

  if (state.card) root.append(renderCard(doc, state.card, a))

  if (state.handoff) {
    const what = state.handoff.reason === 'challenge' ? 'This page asks for human verification.' : 'This field needs you (password, card or code).'
    root.append(el(doc, 'section', { class: 'handoff', role: 'alert' },
      el(doc, 'div', { class: 'card-head' }, el(doc, 'span', { class: 'card-ico warn' }, icon(doc, 'lock')), text(doc, 'h2', 'Your turn')),
      text(doc, 'p', what, { class: 'handoff-what' }),
      text(doc, 'p', HANDOFF_TRUST_TEXT, { class: 'handoff-trust' }),
      text(doc, 'p', 'Do it yourself on the page, then press Continue.', { class: 'hint' }),
      el(doc, 'div', { class: 'row' },
        button(doc, 'Continue', a.resume, { class: 'primary', 'data-action': 'resume' }),
        button(doc, 'Cancel', a.cancel, { class: 'ghost', 'data-action': 'cancel' }))))
  }

  const banner = siteBanner(doc, state, local, a)
  if (banner) root.append(banner)
  if (local.stale) root.append(staleNotice(doc, a))
  if (state.error) root.append(text(doc, 'p', state.error, { class: 'error', role: 'alert' }))

  const dock = el(doc, 'div', { class: 'dock' })
  if (local.pageSite && !local.pageSite.denied) {
    const site = local.pageSite
    const box = el(doc, 'input', { type: 'checkbox', 'data-action': 'page-text', class: 'switch' })
    box.checked = site.on
    box.addEventListener('change', () => a.setPageText(site.origin, box.checked))
    dock.append(el(doc, 'label', { class: 'page-text' }, box, text(doc, 'span', `Read page text on ${hostOf(site.origin)}`)))
  }
  const form = el(doc, 'form', { class: 'composer' })
  const input = el(doc, 'textarea', { name: 'message', rows: '1', placeholder: 'Ask or tell WebAgent…', maxlength: '2000' })
  input.value = local.draft
  const grow = (): void => {
    input.style.height = 'auto'
    input.style.height = `${Math.min(140, input.scrollHeight || 0) || 40}px`
  }
  input.addEventListener('input', () => {
    a.draft(input.value)
    grow()
  })
  input.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) {
      ev.preventDefault()
      form.requestSubmit()
    }
  })
  if (blocked) input.setAttribute('disabled', '')
  form.append(input)
  if (state.busy) {
    form.append(iconButton(doc, 'stop', 'Stop', a.stop, { class: 'icon-btn round stop', 'data-action': 'stop' }))
  } else {
    const b = el(doc, 'button', { type: 'submit', class: 'icon-btn round send', 'aria-label': 'Send', title: 'Send (Enter)', 'data-action': 'send' })
    b.append(icon(doc, 'send'))
    if (blocked) b.setAttribute('disabled', '')
    form.append(b)
  }
  form.addEventListener('submit', (ev) => {
    ev.preventDefault()
    const v = input.value.trim()
    if (v && !blocked) a.send(v)
  })
  dock.append(form)
  root.append(dock)
  return root
}
