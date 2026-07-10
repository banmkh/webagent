import { useEffect, useReducer, useRef, useState } from 'react'
import type { JSX } from 'react'
import type { ApiClient } from './api'
import { toApiError } from './api'
import type { AgentResult, HostContext } from './types'
import { initialState, reducer } from './reducer'
import { AgentResultView, CancelledTurn, StreamingAnswer } from './messages'
import { safeColor } from './color'
import { clearChat, persistChat, rehydrateChat } from './chat-store'

export interface CopilotWidgetProps {
  api: ApiClient
  hostContext: HostContext
  accent?: string
  position?: string
  title?: string
}

const DEFAULT_ACCENT = '#4f46e5'
const DEFAULT_TITLE = 'Co-pilot'

function ProgressDots(): JSX.Element {
  return <p aria-live="polite">…</p>
}

export function CopilotWidget({ api, hostContext, accent, position, title }: CopilotWidgetProps): JSX.Element {
  const [open, setOpen] = useState(false)
  // Rehydrate the conversation from the persistence cookie on mount. Force idle +
  // no error so a reload captured mid-stream never restores a stuck spinner or a
  // half-typed streaming bubble.
  const [state, dispatch] = useReducer(reducer, initialState, () => {
    const turns = rehydrateChat(hostContext.session_ref)
    return turns ? { turns, status: 'idle' as const } : initialState
  })
  const [draft, setDraft] = useState('')
  const [verifyCode, setVerifyCode] = useState('')
  const wrapperRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)

  const pending = state.status === 'pending'
  const side = position === 'left' ? 'left' : 'right'
  const accentColor = (accent && safeColor(accent)) || DEFAULT_ACCENT
  const headerTitle = title || DEFAULT_TITLE

  // A confirmation/verification prompt is only "live" while nothing has resolved it yet,
  // i.e. it is still the most recent turn overall (a cancel or receive appends the next turn).
  const lastTurnIndex = state.turns.length - 1

  useEffect(() => {
    wrapperRef.current?.style.setProperty('--copilot-accent', accentColor)
  }, [accentColor])

  // Abort any in-flight stream if the widget unmounts mid-stream (host removes the widget /
  // navigates away).
  useEffect(() => () => abortRef.current?.abort(), [])

  // Persist the conversation only once it has settled to idle. 'send' and
  // 'streamToken' keep status 'pending', so this never fires per stream token.
  // Empty+idle is exactly the post-'reset' state, so reset purges the cookie in
  // the same branch. status 'error' neither writes nor clears.
  useEffect(() => {
    if (state.status !== 'idle') return
    if (state.turns.length === 0) {
      clearChat()
    } else {
      persistChat(hostContext.session_ref, state.turns)
    }
  }, [state.status, state.turns, hostContext.session_ref])

  async function runApiCall(fn: () => Promise<AgentResult>): Promise<void> {
    try {
      const result = await fn()
      dispatch({ type: 'receive', result })
    } catch (err) {
      dispatch({ type: 'error', error: toApiError(err) })
    }
  }

  async function handleSend(): Promise<void> {
    const text = draft.trim()
    if (!text || pending) return
    setDraft('')
    dispatch({ type: 'send', text })

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller

    await api.chatStream(
      text,
      hostContext,
      {
        onToken: (delta) => dispatch({ type: 'streamToken', text: delta }),
        onResult: (result) => dispatch({ type: 'receive', result }),
        onError: (error) => dispatch({ type: 'error', error }),
      },
      controller.signal,
    )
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
    <div ref={wrapperRef}>
      <button
        onClick={() => setOpen((o) => !o)}
        style={{
          position: 'fixed',
          bottom: 24,
          [side]: 24,
          zIndex: 2147483000,
          padding: '12px 20px',
          background: 'var(--copilot-accent)',
          color: '#fff',
          border: 'none',
          borderRadius: 24,
          cursor: 'pointer',
          fontSize: 14,
          boxShadow: '0 4px 12px rgba(0,0,0,.25)',
        }}
      >
        {open ? 'Close co-pilot' : 'Ask co-pilot'}
      </button>

      {open && (
        <div
          style={{
            position: 'fixed',
            bottom: 76,
            [side]: 24,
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
          <p style={{ margin: '0 0 8px', fontWeight: 700, fontSize: 14 }}>{headerTitle}</p>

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
            if (turn.role === 'assistant-streaming') {
              return <StreamingAnswer key={i} text={turn.text} />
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
