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
    <div>
      <Markdown text={result.answer} />
      {citations.length > 0 && (
        <ul>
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
  return <p style={{ whiteSpace: 'pre-wrap' }}>{result.question}</p>
}

export interface ConfirmationProps {
  result: Extract<AgentResult, { status: 'needs_confirmation' }>
  pending: boolean
  onConfirm: (planId: string) => void
  onCancel: () => void
}

function NeedsConfirmation({ result, pending, onConfirm, onCancel }: ConfirmationProps): JSX.Element {
  const { plan } = result
  return (
    <div>
      <p>Confirm action: {plan.action_name}</p>
      <p style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(plan.action_args)}</p>
      <button disabled={pending} onClick={() => onConfirm(plan.plan_id)}>
        Confirm
      </button>
      <button disabled={pending} onClick={onCancel}>
        Cancel
      </button>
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
    <div>
      <p>Verify action: {plan.action_name}</p>
      {plan.consequences && plan.consequences.length > 0 && (
        <ul>
          {plan.consequences.map((consequence, i) => (
            <li key={i}>{consequence}</li>
          ))}
        </ul>
      )}
      <input
        type="text"
        value={code}
        disabled={pending}
        onChange={(e) => onCodeChange(e.target.value)}
        placeholder="Verification code"
      />
      <button disabled={pending} onClick={() => onVerify(plan.plan_id, code)}>
        Verify
      </button>
      <button disabled={pending} onClick={onCancel}>
        Cancel
      </button>
    </div>
  )
}

function Executed({ result }: { result: Extract<AgentResult, { status: 'executed' }> }): JSX.Element {
  return (
    <div>
      <p>Done.</p>
      <ul>
        {result.result.steps.map((step, i) => (
          <li key={i}>
            {step.action}: {step.ok ? 'ok' : `failed (${step.status_code})`}
            {step.error ? ` — ${step.error}` : ''}
          </li>
        ))}
      </ul>
    </div>
  )
}

function RefusedOrBlocked({ result }: { result: Extract<AgentResult, { status: 'refused' | 'blocked' }> }): JSX.Element {
  // Friendly, actionable message for the auth gate: guests can ask about the docs
  // but must sign in to use the action features (see the CDP-style auth gate).
  if (result.refusal_code === 'authentication_required') {
    return (
      <p role="note" style={{ padding: '8px 10px', background: '#fef3c7', borderRadius: 6, color: '#92400e' }}>
        🔒 Please sign in to use this feature. You can still ask me questions about the docs.
      </p>
    )
  }
  return <p>{result.status === 'refused' ? 'Refused' : 'Blocked'}: {result.refusal_code}</p>
}

export function CancelledTurn(): JSX.Element {
  return <p>Request cancelled.</p>
}

// The in-progress assistant message while token deltas are streaming in. Re-lexes the full
// accumulated text on each render (see markdown.tsx) — cheap at chat-message length, and
// `result` (authoritative) replaces this turn outright once it arrives, so it never needs to
// reconcile with the final render.
export function StreamingAnswer({ text }: { text: string }): JSX.Element {
  return <Markdown text={text} />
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
        return <p>Confirmation requested: {result.plan.action_name}</p>
      }
      return <NeedsConfirmation result={result} pending={pending} onConfirm={onConfirm} onCancel={onCancel} />
    case 'needs_verification':
      if (!live) {
        return <p>Verification requested: {result.plan.action_name}</p>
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
