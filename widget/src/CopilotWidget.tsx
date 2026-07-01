import { useReducer, useState } from 'react'
import type { JSX } from 'react'
import type { ApiClient } from './api'
import type { AgentResult, ApiError, HostContext } from './types'
import { initialState, reducer } from './reducer'
import { AgentResultView, CancelledTurn } from './messages'

export interface CopilotWidgetProps {
  api: ApiClient
  hostContext: HostContext
}

function ProgressDots(): JSX.Element {
  return <p aria-live="polite">…</p>
}

export function CopilotWidget({ api, hostContext }: CopilotWidgetProps): JSX.Element {
  const [open, setOpen] = useState(false)
  const [state, dispatch] = useReducer(reducer, initialState)
  const [draft, setDraft] = useState('')
  const [verifyCode, setVerifyCode] = useState('')

  const pending = state.status === 'pending'

  // A confirmation/verification prompt is only "live" while nothing has resolved it yet,
  // i.e. it is still the most recent turn overall (a cancel or receive appends the next turn).
  const lastTurnIndex = state.turns.length - 1

  async function runApiCall(fn: () => Promise<AgentResult>): Promise<void> {
    try {
      const result = await fn()
      dispatch({ type: 'receive', result })
    } catch (err) {
      const apiError = err as { code?: string; message?: string }
      const error: ApiError = { code: apiError.code ?? 'unknown', message: apiError.message ?? 'Unknown error' }
      dispatch({ type: 'error', error })
    }
  }

  async function handleSend(): Promise<void> {
    const text = draft.trim()
    if (!text || pending) return
    setDraft('')
    dispatch({ type: 'send', text })
    await runApiCall(() => api.chat(text, hostContext))
  }

  async function handleConfirm(planId: string): Promise<void> {
    if (pending) return
    dispatch({ type: 'confirmSent' })
    setVerifyCode('')
    await runApiCall(() => api.confirm(planId, hostContext))
  }

  async function handleVerify(planId: string, code: string): Promise<void> {
    if (pending) return
    dispatch({ type: 'confirmSent' })
    setVerifyCode('')
    await runApiCall(() => api.confirm(planId, hostContext, code))
  }

  function handleCancel(): void {
    dispatch({ type: 'cancel' })
    setVerifyCode('')
  }

  return (
    <div>
      <button
        onClick={() => setOpen((o) => !o)}
        style={{
          position: 'fixed',
          bottom: 24,
          right: 24,
          zIndex: 2147483000,
          padding: '12px 20px',
          background: '#4f46e5',
          color: '#fff',
          border: 'none',
          borderRadius: 24,
          cursor: 'pointer',
          fontSize: 14,
          boxShadow: '0 4px 12px rgba(79,70,229,.4)',
        }}
      >
        {open ? 'Close co-pilot' : 'Ask co-pilot'}
      </button>

      {open && (
        <div
          style={{
            position: 'fixed',
            bottom: 76,
            right: 24,
            width: 340,
            maxHeight: 480,
            overflowY: 'auto',
            background: '#fff',
            border: '1px solid #e5e7eb',
            borderRadius: 12,
            padding: 16,
            zIndex: 2147483000,
            boxShadow: '0 4px 16px rgba(0,0,0,.1)',
            fontFamily: 'sans-serif',
            fontSize: 13,
            color: '#374151',
          }}
        >
          {state.turns.map((turn, i) => {
            if (turn.role === 'user') {
              return (
                <p key={i} style={{ whiteSpace: 'pre-wrap', fontWeight: 600 }}>
                  {turn.text}
                </p>
              )
            }
            if (turn.role === 'assistant-cancelled') {
              return <CancelledTurn key={i} />
            }
            return (
              <AgentResultView
                key={i}
                result={turn.result}
                live={i === lastTurnIndex}
                pending={pending}
                verifyCode={verifyCode}
                onVerifyCodeChange={setVerifyCode}
                onConfirm={handleConfirm}
                onVerify={handleVerify}
                onCancel={handleCancel}
              />
            )
          })}

          {pending && <ProgressDots />}

          {state.status === 'error' && state.error && (
            <p role="alert" style={{ color: '#b91c1c' }}>
              {state.error.message} ({state.error.code})
            </p>
          )}

          <textarea
            value={draft}
            disabled={pending}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask something…"
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '8px 10px',
              border: '1px solid #d1d5db',
              borderRadius: 6,
              fontSize: 13,
              marginTop: 8,
            }}
          />
          <button disabled={pending || !draft.trim()} onClick={handleSend} style={{ marginTop: 8 }}>
            Send
          </button>
        </div>
      )}
    </div>
  )
}
