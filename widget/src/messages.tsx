import type { JSX } from 'react'
import type { AgentResult, Citation } from './types'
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

export interface ConfirmationProps {
  result: Extract<AgentResult, { status: 'needs_confirmation' }>
  pending: boolean
  onConfirm: (planId: string) => void
  onCancel: () => void
}

function NeedsConfirmation({ result, pending, onConfirm, onCancel }: ConfirmationProps): JSX.Element {
  const { plan } = result
  const args = Object.entries(plan.action_args ?? {})
  return (
    <div className="cp-card">
      <div className="cp-card-title">
        Confirm action: {plan.action_name}
        <span className="cp-lv">confirm</span>
      </div>
      {args.length > 0 && (
        <ul className="cp-conseq">
          {args.map(([k, v]) => (
            <li key={k}>
              {k}: {String(v)}
            </li>
          ))}
        </ul>
      )}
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

export interface VerificationProps {
  result: Extract<AgentResult, { status: 'needs_verification' }>
  pending: boolean
  code: string
  onCodeChange: (code: string) => void
  onVerify: (planId: string, code: string) => void
  onCancel: () => void
}

function NeedsVerification({ result, pending, code, onCodeChange, onVerify, onCancel }: VerificationProps): JSX.Element {
  const { plan } = result
  return (
    <div className="cp-card">
      <div className="cp-card-title">
        Verify action: {plan.action_name}
        <span className="cp-lv">verify</span>
      </div>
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
  onCancel: () => void
}

export function AgentResultView(props: AgentResultViewProps): JSX.Element {
  const { result, live, pending, verifyCode, onVerifyCodeChange, onConfirm, onVerify, onCancel } = props

  switch (result.status) {
    case 'answered':
      return <Answered result={result} />
    case 'needs_clarification':
      return <NeedsClarification result={result} />
    case 'needs_confirmation':
      if (!live) {
        return <div className="cp-bubble">Confirmation requested: {result.plan.action_name}</div>
      }
      return <NeedsConfirmation result={result} pending={pending} onConfirm={onConfirm} onCancel={onCancel} />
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
          onCancel={onCancel}
        />
      )
    case 'executed':
      return <Executed result={result} />
    case 'refused':
    case 'blocked':
      return <RefusedOrBlocked result={result} />
  }
}
