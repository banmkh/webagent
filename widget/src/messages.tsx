import { useEffect, useState, type JSX } from 'react'
import type { AgentResult, Citation, EditableArgSpec, Plan } from './types'
import { safeHref } from './url'
import { Markdown } from './markdown'

function CitationLink({ citation }: { citation: Citation }): JSX.Element {
  const href = citation.url ? safeHref(citation.url) : null
  const label = citation.title ?? citation.source ?? citation.url ?? '(source)'
  if (href === null) {
    return <span>{label}</span>
  }
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {label}
    </a>
  )
}

// First-occurrence-wins de-dupe by `source`; citations without a `source` have no dedup key
// and are always kept.
function dedupeCitations(citations: Citation[]): Citation[] {
  const seen = new Map<string, Citation>()
  const deduped: Citation[] = []
  for (const citation of citations) {
    if (citation.source === undefined) {
      deduped.push(citation)
      continue
    }
    if (!seen.has(citation.source)) {
      seen.set(citation.source, citation)
      deduped.push(citation)
    }
  }
  return deduped
}

function Answered({ result }: { result: Extract<AgentResult, { status: 'answered' }> }): JSX.Element {
  const citations = result.citations ? dedupeCitations(result.citations) : []
  return (
    <div className="cp-bubble">
      <Markdown text={result.answer} />
      {citations.length > 0 && (
        <ul className="cp-cites">
          {citations.map((citation, i) => (
            <li key={i}>
              <CitationLink citation={citation} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function NeedsClarification({ result }: { result: Extract<AgentResult, { status: 'needs_clarification' }> }): JSX.Element {
  return <div className="cp-bubble" style={{ whiteSpace: 'pre-wrap' }}>{result.question}</div>
}

// ── Confirm-card parameter display + editing (slice D) ────────────────────────

// The specs the edit form renders: the server-declared allow-list when present,
// else (older planner) the current args' own keys.
function editSpecs(plan: Plan): EditableArgSpec[] {
  if (plan.editable_args && plan.editable_args.length > 0) return plan.editable_args
  return Object.keys(plan.action_args ?? {}).map((name) => ({ name, required: false }))
}

// Text inputs produce strings; restore the ORIGINAL value's type where one
// existed so numeric/boolean args survive a round-trip. New args stay strings —
// the server's validation is the authority either way.
function coerceLikeOriginal(raw: string, original: unknown): unknown {
  if (typeof original === 'number') {
    const n = Number(raw)
    if (raw.trim() !== '' && Number.isFinite(n)) return n
  }
  if (typeof original === 'boolean') {
    if (raw === 'true') return true
    if (raw === 'false') return false
  }
  return raw
}

interface ArgEditorProps {
  plan: Plan
  pending: boolean
  onRevise: (planId: string, args: Record<string, unknown>) => void
  onClose: () => void
}

function ArgEditor({ plan, pending, onRevise, onClose }: ArgEditorProps): JSX.Element {
  const specs = editSpecs(plan)
  const [draft, setDraft] = useState<Record<string, string>>(() => {
    const d: Record<string, string> = {}
    for (const spec of specs) {
      const v = (plan.action_args ?? {})[spec.name]
      d[spec.name] = v === undefined || v === null ? '' : String(v)
    }
    return d
  })

  const missingRequired = specs.some((s) => s.required && draft[s.name].trim() === '')

  function save(): void {
    const args: Record<string, unknown> = {}
    for (const spec of specs) {
      const raw = draft[spec.name]
      if (raw.trim() === '') continue // cleared optional arg → omitted
      args[spec.name] = coerceLikeOriginal(raw, (plan.action_args ?? {})[spec.name])
    }
    onRevise(plan.plan_id, args)
  }

  return (
    <div className="cp-editor">
      {specs.map((spec) => (
        <div className="cp-editrow" key={spec.name}>
          <label htmlFor={`cp-edit-${plan.plan_id}-${spec.name}`}>
            {spec.name}
            {spec.required && ' *'}
          </label>
          {draft[spec.name].length > 80 ? (
            <textarea
              id={`cp-edit-${plan.plan_id}-${spec.name}`}
              name={spec.name}
              rows={4}
              value={draft[spec.name]}
              disabled={pending}
              onChange={(e) => setDraft({ ...draft, [spec.name]: e.target.value })}
            />
          ) : (
            <input
              id={`cp-edit-${plan.plan_id}-${spec.name}`}
              name={spec.name}
              type="text"
              value={draft[spec.name]}
              disabled={pending}
              placeholder={spec.description || undefined}
              onChange={(e) => setDraft({ ...draft, [spec.name]: e.target.value })}
            />
          )}
        </div>
      ))}
      <div className="cp-acts">
        <button className="cp-btn cp-primary" disabled={pending || missingRequired} onClick={save}>
          Save changes
        </button>
        <button className="cp-btn cp-ghost" disabled={pending} onClick={onClose}>
          Back
        </button>
      </div>
    </div>
  )
}

function PlanArgList({ plan }: { plan: Plan }): JSX.Element | null {
  const args = Object.entries(plan.action_args ?? {})
  if (args.length === 0) return null
  return (
    <ul className="cp-conseq">
      {args.map(([k, v]) => (
        <li key={k}>
          <span className="cp-argname">{k}:</span> {String(v)}
        </li>
      ))}
    </ul>
  )
}

export interface ConfirmationProps {
  result: Extract<AgentResult, { status: 'needs_confirmation' }>
  pending: boolean
  onConfirm: (planId: string) => void
  onRevise: (planId: string, args: Record<string, unknown>) => void
  onCancel: () => void
  // DOM agent: highlight the page elements (by snapshot ref) a ui_* confirm card refers to.
  onHighlight?: (targets: string[]) => void
}

// Shown on a confirm/verify card that sits mid-chain: after approval the host keeps
// going with the rest of the user's request, so the user knows this isn't the last step.
function ChainNote({ chain }: { chain?: boolean }): JSX.Element | null {
  if (!chain) return null
  return <div className="cp-chainnote">More steps follow — after you approve this, the assistant continues with the rest of your request.</div>
}

const UI_VERBS: Record<string, string> = { ui_click: 'click', ui_fill: 'fill', ui_select: 'select' }

// DOM-agent confirm card. Everything shown is the server's FROZEN view of the target, never
// anything re-read from the live page. No Edit: a UI plan can't be revised.
function UiStepCard({ result, pending, onConfirm, onCancel, onHighlight }: ConfirmationProps): JSX.Element {
  const { plan } = result
  const ui = plan.ui!
  const verb = UI_VERBS[ui.tool] ?? ui.tool
  const title = ui.elements.length === 1 ? `${verb} “${ui.elements[0].label}”` : `${verb} ${ui.elements.length} fields`
  useEffect(() => {
    onHighlight?.(ui.elements.map((e) => e.target))
  }, [])
  return (
    <div className="cp-card">
      <div className="cp-card-title">
        Confirm: {title}
        <span className="cp-lv">confirm</span>
      </div>
      <ul className="cp-conseq">
        {ui.elements.map((e) => (
          <li key={e.target} onMouseEnter={() => onHighlight?.([e.target])}>
            <span className="cp-argname">{e.label}</span>
            {e.value != null && <>: {e.value}</>}
          </li>
        ))}
      </ul>
      {ui.reason && <div className="cp-chainnote">Why I'm asking: {ui.reason}</div>}
      <ChainNote chain={result.chain} />
      <div className="cp-acts">
        <button className="cp-btn cp-primary" disabled={pending} onClick={() => onConfirm(plan.plan_id)}>
          Confirm
        </button>
        <button className="cp-btn cp-ghost" disabled={pending} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  )
}

function NeedsConfirmation(props: ConfirmationProps): JSX.Element {
  const { result, pending, onConfirm, onRevise, onCancel } = props
  const { plan } = result
  const [editing, setEditing] = useState(false)
  if (plan.ui) return <UiStepCard {...props} />
  return (
    <div className="cp-card">
      <div className="cp-card-title">
        Confirm action: {plan.action_name}
        <span className="cp-lv">confirm</span>
      </div>
      {editing ? (
        <ArgEditor plan={plan} pending={pending} onRevise={onRevise} onClose={() => setEditing(false)} />
      ) : (
        <>
          <PlanArgList plan={plan} />
          <ChainNote chain={result.chain} />
          <div className="cp-acts">
            <button className="cp-btn cp-primary" disabled={pending} onClick={() => onConfirm(plan.plan_id)}>
              Confirm
            </button>
            <button className="cp-btn cp-ghost" disabled={pending} onClick={() => setEditing(true)}>
              Edit
            </button>
            <button className="cp-btn cp-ghost" disabled={pending} onClick={onCancel}>
              Cancel
            </button>
          </div>
        </>
      )}
    </div>
  )
}

export interface VerificationProps {
  result: Extract<AgentResult, { status: 'needs_verification' }>
  pending: boolean
  code: string
  onCodeChange: (code: string) => void
  onVerify: (planId: string, code: string) => void
  onRevise: (planId: string, args: Record<string, unknown>) => void
  onCancel: () => void
}

// Where the user's one-time code comes from (L3). Presentation only — the server
// decides which codes it accepts.
function VerifyHint({ channel }: { channel?: string }): JSX.Element | null {
  if (channel === 'host_delivered') {
    return <div className="cp-chainnote">We sent a one-time code to you through this site (check your messages). Enter it to continue.</div>
  }
  if (channel === 'ui_fixed_code') {
    return <div className="cp-chainnote">This step can move money or change your account. Type 000000 to confirm.</div>
  }
  if (channel === 'unavailable') {
    return <div className="cp-chainnote">Verification is not available right now — this action can't be completed here.</div>
  }
  return null
}

function NeedsVerification({ result, pending, code, onCodeChange, onVerify, onRevise, onCancel }: VerificationProps): JSX.Element {
  const { plan } = result
  const [editing, setEditing] = useState(false)
  if (editing) {
    // Editing an L3 plan needs no code — the REPLACEMENT plan still demands the
    // second factor on its own confirm.
    return (
      <div className="cp-card">
        <div className="cp-card-title">
          Verify action: {plan.action_name}
          <span className="cp-lv">verify</span>
        </div>
        <ArgEditor plan={plan} pending={pending} onRevise={onRevise} onClose={() => setEditing(false)} />
      </div>
    )
  }
  return (
    <div className="cp-card">
      <div className="cp-card-title">
        Verify action: {plan.action_name}
        <span className="cp-lv">verify</span>
      </div>
      {plan.ui ? (
        // An L3 page step: the server's FROZEN view of the target, like the L2 page-step card.
        <ul className="cp-conseq">
          {plan.ui.elements.map((e) => (
            <li key={e.target}>
              <span className="cp-argname">{e.label}</span>
              {e.value != null && <>: {e.value}</>}
            </li>
          ))}
        </ul>
      ) : (
        <PlanArgList plan={plan} />
      )}
      <ChainNote chain={result.chain} />
      {plan.consequences && plan.consequences.length > 0 && (
        <ul className="cp-conseq">
          {plan.consequences.map((consequence, i) => (
            <li key={i}>{consequence}</li>
          ))}
        </ul>
      )}
      <div className="cp-code">
        {/* Masked: the verification code is a secret second factor, so it renders as
            dots (•) like a password, not plain digits. */}
      <VerifyHint channel={plan.verification_channel} />
        <input
          type="password"
          value={code}
          disabled={pending}
          onChange={(e) => onCodeChange(e.target.value)}
          placeholder="Verification code"
          inputMode="numeric"
          autoComplete="one-time-code"
        />
      </div>
      <div className="cp-acts">
        <button className="cp-btn cp-primary" disabled={pending} onClick={() => onVerify(plan.plan_id, code)}>
          Verify
        </button>
        {!plan.ui && (
          <button className="cp-btn cp-ghost" disabled={pending} onClick={() => setEditing(true)}>
            Edit
          </button>
        )}
        <button className="cp-btn cp-ghost" disabled={pending} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  )
}

// ── Rendering an executed action's returned data (host-agnostic) ──────────────

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

// A human label for one list item: prefer a name-like field, then a nested
// object's name, then an id, then the raw value.
function itemLabel(item: unknown): string {
  if (isRecord(item)) {
    for (const k of ['title', 'name', 'label', 'display_name', 'username', 'key_code', 'email']) {
      if (typeof item[k] === 'string' && item[k]) return item[k] as string
    }
    if (isRecord(item.game) && typeof item.game.title === 'string') return item.game.title
    if (typeof item.id === 'string') return item.id
  }
  if (typeof item === 'string' || typeof item === 'number') return String(item)
  return JSON.stringify(item)
}

// A short detail suffix (price / genre) when present, for nicer list rows.
function itemDetail(item: unknown): string {
  const src = isRecord(item) && isRecord(item.game) ? item.game : item
  if (!isRecord(src)) return ''
  const bits: string[] = []
  if (typeof src.genre === 'string' && src.genre) bits.push(src.genre)
  if (typeof src.price === 'number') bits.push(src.price === 0 ? 'Free' : `$${src.price}`)
  return bits.length ? ` — ${bits.join(', ')}` : ''
}

// Pull an array payload out of common response shapes.
function asList(data: unknown): unknown[] | null {
  if (Array.isArray(data)) return data
  if (isRecord(data)) {
    for (const k of ['items', 'data', 'results', 'games']) {
      if (Array.isArray(data[k])) return data[k] as unknown[]
    }
  }
  return null
}

// Render an action's returned data: a list, an object's scalar fields, or JSON.
function ResultData({ data }: { data: unknown }): JSX.Element | null {
  if (data === null || data === undefined) return null
  const list = asList(data)
  if (list) {
    if (list.length === 0) return <p style={{ opacity: 0.7 }}>No results.</p>
    return (
      <ul>
        {list.slice(0, 20).map((item, i) => (
          <li key={i}>{itemLabel(item)}{itemDetail(item)}</li>
        ))}
        {list.length > 20 ? <li style={{ opacity: 0.7 }}>…and {list.length - 20} more</li> : null}
      </ul>
    )
  }
  if (isRecord(data)) {
    const entries = Object.entries(data).filter(
      ([, v]) => v === null || ['string', 'number', 'boolean'].includes(typeof v),
    )
    if (entries.length) {
      return (
        <ul>
          {entries.map(([k, v]) => (
            <li key={k}><strong>{k}:</strong> {String(v)}</li>
          ))}
        </ul>
      )
    }
  }
  return <pre>{JSON.stringify(data, null, 2)}</pre>
}

function Executed({ result }: { result: Extract<AgentResult, { status: 'executed' }> }): JSX.Element {
  const steps = (
    <div className="cp-result">
      {result.result.steps.map((step, i) => {
        if (!step.ok) {
          return (
            <p key={i} className="cp-fail">
              {step.action} failed ({step.status_code}){step.error ? ` — ${step.error}` : ''}
            </p>
          )
        }
        // Success: show the returned data if any (reads), else a plain confirmation (writes).
        return step.result != null ? (
          <ResultData key={i} data={step.result} />
        ) : (
          <p key={i}>Done.</p>
        )
      })}
    </div>
  )
  // Server-side narration (NARRATE_RESULTS): the short answer becomes the primary
  // presentation; the structured data stays available (source of truth) but collapsed.
  if (!result.answer) return <div className="cp-bubble">{steps}</div>
  return (
    <div className="cp-bubble cp-result">
      <Markdown text={result.answer} />
      <details>
        <summary>Show data</summary>
        {steps}
      </details>
    </div>
  )
}

const UI_REFUSALS: Record<string, string> = {
  ui_unknown_element: "I couldn't find that control on the page.",
  ui_sensitive_field: "I won't touch password, card or security-code fields.",
  ui_cross_origin: "I won't follow links or forms that leave this site.",
  ui_level_refused: 'That action is too sensitive for me to do on the page. Please do it yourself.',
  ui_invalid_step: "I couldn't work out a safe way to do that step.",
  ui_revise_unsupported: "Page steps can't be edited — cancel and ask again.",
  ui_origin_changed: 'The page changed to another site, so I stopped.',
  ui_page_changed: 'The page changed while I was working, so I stopped. Ask me again.',
  ui_refused_widget: "I won't click inside the assistant itself.",
  ui_refused_sensitive: "I won't touch password, card or security-code fields.",
  ui_refused_cross_origin: "I won't follow links or forms that leave this site.",
  ui_invalid: "I couldn't carry out that step on this page.",
}

function RefusedOrBlocked({ result }: { result: Extract<AgentResult, { status: 'refused' | 'blocked' }> }): JSX.Element {
  // Friendly, actionable message for the auth gate: guests can ask about the docs
  // but must sign in to use the action features (see the CDP-style auth gate).
  if (result.refusal_code === 'authentication_required') {
    return (
      <p role="note" className="cp-note">
        🔒 Please sign in to use this feature. You can still ask me questions about the docs.
      </p>
    )
  }
  const friendly = UI_REFUSALS[result.refusal_code]
  if (friendly) return <p role="note" className="cp-note">{friendly}</p>
  return <div className="cp-bubble">{result.status === 'refused' ? 'Refused' : 'Blocked'}: {result.refusal_code}</div>
}

export function CancelledTurn(): JSX.Element {
  return <div className="cp-bubble">Request cancelled.</div>
}

// The in-progress assistant message while token deltas are streaming in. Re-lexes the full
// accumulated text on each render (see markdown.tsx) — cheap at chat-message length, and
// `result` (authoritative) replaces this turn outright once it arrives, so it never needs to
// reconcile with the final render.
export function StreamingAnswer({ text }: { text: string }): JSX.Element {
  return (
    <div className="cp-bubble">
      <Markdown text={text} />
    </div>
  )
}

export interface AgentResultViewProps {
  result: AgentResult
  live: boolean
  pending: boolean
  verifyCode: string
  onVerifyCodeChange: (code: string) => void
  onConfirm: (planId: string) => void
  onVerify: (planId: string, code: string) => void
  onRevise: (planId: string, args: Record<string, unknown>) => void
  onCancel: () => void
  onHighlight?: (targets: string[]) => void
}

export function AgentResultView(props: AgentResultViewProps): JSX.Element {
  const { result, live, pending, verifyCode, onVerifyCodeChange, onConfirm, onVerify, onRevise, onCancel, onHighlight } = props

  switch (result.status) {
    case 'answered':
      return <Answered result={result} />
    case 'needs_clarification':
      return <NeedsClarification result={result} />
    case 'needs_confirmation':
      if (!live) {
        return <div className="cp-bubble">Confirmation requested: {result.plan.action_name}</div>
      }
      return (
        <NeedsConfirmation
          result={result}
          pending={pending}
          onConfirm={onConfirm}
          onRevise={onRevise}
          onCancel={onCancel}
          onHighlight={onHighlight}
        />
      )
    case 'needs_verification':
      if (!live) {
        return <div className="cp-bubble">Verification requested: {result.plan.action_name}</div>
      }
      return (
        <NeedsVerification
          result={result}
          pending={pending}
          code={verifyCode}
          onCodeChange={onVerifyCodeChange}
          onVerify={onVerify}
          onRevise={onRevise}
          onCancel={onCancel}
        />
      )
    case 'executed':
      return <Executed result={result} />
    case 'refused':
    case 'blocked':
      return <RefusedOrBlocked result={result} />
    case 'execute':
      return <div className="cp-bubble">Running step: {result.tool_name}</div>
    case 'done':
      return (
        <div className="cp-bubble">
          <Markdown text={result.answer} />
        </div>
      )
  }
}
