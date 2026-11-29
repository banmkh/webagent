import { useEffect, useReducer, useRef, useState } from 'react'
import type { JSX, KeyboardEvent } from 'react'
import type { ApiClient } from './api'
import { toApiError } from './api'
import type { AgentResult, HostContext } from './types'
import type { State } from './reducer'
import { initialState, reducer } from './reducer'
import { AgentResultView, CancelledTurn, StreamingAnswer } from './messages'
import { safeColor } from './color'
import { distillHistory } from './history'
import { highlight } from './dom-actions'
import { createUiContext, resumeAfterConfirm, runUiLoop, type UiLoopContext } from './ui-agent'
import { loadTurns, persistTurns } from './persistence'
import { registerResetHandler, registerRestoreHandler } from './control'
import { WIDGET_CSS } from './styles'
import { emit, setTelemetryUser } from './telemetry'
import { SparkIcon, SendIcon, GearIcon } from './icons'
import { THEMES, loadTheme, saveTheme, type ThemeId } from './theme'
import { SIZES, loadSize, saveSize, type SizeId } from './size'

// Client-side history budget (mirrors the server defaults; the server re-trims to its own
// config regardless, so these are just an upper bound on what we send).
const HISTORY_MAX_TURNS = 3
const HISTORY_MAX_CHARS = 400

export interface CopilotWidgetProps {
  api: ApiClient
  hostContext: HostContext
  accent?: string
  position?: string
  title?: string
  // Opt-in DOM agent (data-ui-agent="true"): plan-and-run page steps instead of streaming chat.
  uiAgent?: boolean
  // The widget's own root; the agent never snapshots or acts inside it.
  widgetRoot?: Element | null
}

// Slate's action color. `data-accent` still overrides via --copilot-accent.
const DEFAULT_ACCENT = '#20242c'
const DEFAULT_TITLE = 'Co-pilot'

// Empty-state starter prompts (host-agnostic; safe on any site).
const SUGGESTIONS = ['What can you do?', 'Check my balance', 'My games']

function emitResult(result: AgentResult, extra: Record<string, unknown> = {}): void {
  const r = result as unknown as Record<string, unknown>
  emit('result_shown', {
    status: r.status, tool: r.tool_name ?? '', refusal_code: r.refusal_code ?? '', ...extra,
  })
}

function emitError(err: unknown): void {
  emit('error_shown', { code: toApiError(err).code })
}

function ProgressDots(): JSX.Element {
  return (
    <div className="cp-row cp-bot">
      <div className="cp-bavatar" aria-hidden="true">✦</div>
      <p className="cp-dots" aria-live="polite">
        •••
      </p>
    </div>
  )
}

export function CopilotWidget({ api, hostContext, accent, position, title, uiAgent, widgetRoot }: CopilotWidgetProps): JSX.Element {
  const [open, setOpen] = useState(false)
  // The identity whose transcript is currently shown + persisted. Starts at the mounted user_ref
  // and moves as the host signals login (restore) / logout (reset) without a page reload.
  const [activeRef, setActiveRef] = useState(hostContext.user_ref)
  // Rehydrate the mounted user's transcript on first render so a page reload keeps the
  // conversation. loadTurns() reads only that user's own per-user entry.
  const [state, dispatch] = useReducer(reducer, hostContext.user_ref, (userRef): State => ({
    ...initialState,
    turns: loadTurns(userRef),
  }))
  const [draft, setDraft] = useState('')
  const [verifyCode, setVerifyCode] = useState('')
  const [theme, setTheme] = useState<ThemeId>(loadTheme)
  const [size, setSize] = useState<SizeId>(loadSize)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const wrapperRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)
  const uiCtxRef = useRef<UiLoopContext | null>(null)

  // Theme and size both live in the gear menu; changing one keeps it open so the user can
  // tweak the other or compare. Each choice persists to its own cookie (theme.ts / size.ts).
  function pickTheme(id: ThemeId): void {
    setTheme(id)
    saveTheme(id)
  }

  function pickSize(id: SizeId): void {
    setSize(id)
    saveSize(id)
  }

  const pending = state.status === 'pending' || state.status === 'running_ui'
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

  // Persist under the ACTIVE user's key, only once a turn has settled (status 'idle'): this
  // skips per-token churn during streaming (streamToken keeps status 'pending') and writes once
  // after each answer/execution or cancel. Keyed on activeRef so a logout (which switches
  // activeRef to the guest id) can never overwrite the logged-in user's saved transcript.
  useEffect(() => {
    if (state.status === 'idle') persistTurns(activeRef, state.turns)
  }, [state.turns, state.status, activeRef])

  // The host calls window.Copilot.reset() on logout: clear the on-screen conversation for
  // privacy and switch the active identity to the anonymous guest id — WITHOUT deleting the
  // logged-in user's stored transcript, so logging back in can restore it.
  useEffect(
    () =>
      registerResetHandler(() => {
        abortRef.current?.abort()
        setActiveRef(hostContext.session_ref)
        emit('user_logout')
        dispatch({ type: 'reset' })
      }),
    [hostContext.session_ref],
  )

  // The host calls window.Copilot.restore(userRef) on login: make that user active and
  // rehydrate their saved transcript into the view (empty if they have none yet). Batched with
  // setActiveRef so the persist effect sees the loaded turns, never an empty intermediate state.
  useEffect(
    () =>
      registerRestoreHandler((userRef) => {
        setActiveRef(userRef)
        setTelemetryUser(userRef)
        emit('user_login')
        dispatch({ type: 'load', turns: loadTurns(userRef) })
      }),
    [],
  )

  async function runApiCall(fn: () => Promise<AgentResult>): Promise<void> {
    try {
      const result = await fn()
      emitResult(result)
      dispatch({ type: 'receive', result })
    } catch (err) {
      emitError(err)
      dispatch({ type: 'error', error: toApiError(err) })
    }
  }

  function uiDeps() {
    return { api, hostContext, widgetRoot, onStep: (text: string) => dispatch({ type: 'uiStep', text }) }
  }

  async function finishUiLoop(run: Promise<{ result: AgentResult; ctx: UiLoopContext }>): Promise<void> {
    try {
      const { result, ctx } = await run
      uiCtxRef.current = ctx.pendingPlan ? ctx : null
      emitResult(result, { ui_steps: ctx.step })
      dispatch({ type: 'receive', result })
    } catch (err) {
      uiCtxRef.current = null
      emitError(err)
      dispatch({ type: 'error', error: toApiError(err) })
    }
  }

  function highlightTargets(targets: string[]): void {
    const registry = uiCtxRef.current?.registry
    for (const t of targets) {
      const el = registry?.get(t)?.el.deref()
      if (el?.isConnected) highlight(el, 2500)
    }
  }

  async function handleSend(): Promise<void> {
    const text = draft.trim()
    if (!text || pending) return
    // Distill PRIOR turns before appending the new one, so history is strictly the context that
    // preceded this message. Assistant turns are distilled from structure, never result bodies.
    const history = distillHistory(state.turns, HISTORY_MAX_TURNS, HISTORY_MAX_CHARS)
    setDraft('')
    emit('message_sent', { chars: text.length, ui_agent: !!uiAgent, history_turns: history.length, path: window.location.pathname })
    dispatch({ type: 'send', text })

    if (uiAgent) {
      uiCtxRef.current = null
      await finishUiLoop(runUiLoop(createUiContext(text, history), uiDeps()))
      return
    }

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller

    await api.chatStream(
      text,
      hostContext,
      {
        onToken: (delta) => dispatch({ type: 'streamToken', text: delta }),
        onResult: (result) => {
          emitResult(result)
          dispatch({ type: 'receive', result })
        },
        onError: (error) => {
          emit('error_shown', { code: error.code })
          dispatch({ type: 'error', error })
        },
      },
      controller.signal,
      history,
    )
  }

  async function handleConfirm(planId: string): Promise<void> {
    if (pending) return
    emit('confirm_click', { plan_id: planId })
    dispatch({ type: 'confirmSent' })
    setVerifyCode('')
    const uiCtx = uiCtxRef.current
    if (uiCtx?.pendingPlan?.planId === planId) {
      await finishUiLoop(api.confirm(planId, hostContext).then((r) => resumeAfterConfirm(uiCtx, r, uiDeps())))
      return
    }
    await runApiCall(() => api.confirm(planId, hostContext))
  }

  async function handleVerify(planId: string, code: string): Promise<void> {
    if (pending) return
    emit('verify_submit', { plan_id: planId, code_chars: code.length })
    dispatch({ type: 'confirmSent' })
    setVerifyCode('')
    const uiCtx = uiCtxRef.current
    try {
      const result = await api.confirm(planId, hostContext, code)
      if (uiCtx?.pendingPlan?.planId === planId && !(result.status === 'blocked' && result.refusal_code === 'verification_failed')) {
        // An L3 page step: the confirm returns the frozen ui_* step; the loop runs it and goes on.
        await finishUiLoop(Promise.resolve(result).then((r) => resumeAfterConfirm(uiCtx, r, uiDeps())))
        return
      }
      if (result.status === 'blocked' && result.refusal_code === 'verification_failed') {
        // A wrong code leaves the plan pending server-side (verify-before-claim, below
        // the attempt cap) — keep the Verify card live so the user can retry instead of
        // burying it under a blocked turn. A lock-out (verification_locked) or any other
        // outcome resolves the card as usual.
        emit('verify_failed', { plan_id: planId })
        dispatch({ type: 'error', error: { code: 'verification_failed', message: 'Wrong code — check the message you received and try again' } })
      } else {
        dispatch({ type: 'receive', result })
      }
    } catch (err) {
      dispatch({ type: 'error', error: toApiError(err) })
    }
  }

  async function handleRevise(planId: string, args: Record<string, unknown>): Promise<void> {
    if (pending) return
    emit('revise_submit', { plan_id: planId, fields: Object.keys(args) })
    dispatch({ type: 'confirmSent' })
    setVerifyCode('')
    try {
      const result = await api.revise(planId, hostContext, args)
      if (result.status === 'needs_confirmation' || result.status === 'needs_verification') {
        // The replacement card supersedes the old one (which is now non-live and
        // renders inert; its plan was consumed server-side).
        dispatch({ type: 'receive', result })
      } else {
        // A refused edit (invalid args, expired plan, …) leaves the ORIGINAL plan
        // untouched server-side — surface the reason as an error banner and keep
        // the current card live instead of burying it under a refused turn.
        const code = result.status === 'refused' || result.status === 'blocked' ? result.refusal_code : result.status
        dispatch({ type: 'error', error: { code, message: 'Edit not applied' } })
      }
    } catch (err) {
      dispatch({ type: 'error', error: toApiError(err) })
    }
  }

  function handleCancel(): void {
    emit('cancel_click')
    uiCtxRef.current = null
    dispatch({ type: 'cancel' })
    setVerifyCode('')
  }

  const empty = state.turns.length === 0
  const pos = { [side]: 24 } as const

  function onComposerKey(e: KeyboardEvent<HTMLTextAreaElement>): void {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void handleSend()
    }
  }

  return (
    <div ref={wrapperRef} className="cp-root" data-cp-theme={theme} data-cp-size={size}>
      {/* Static CSS constant rendered as the text child of a <style> element — no user
          data and no raw-HTML sink, so the widget's XSS guard stays satisfied. */}
      <style>{WIDGET_CSS}</style>

      <button className="cp-fab" style={pos} onClick={() => setOpen((o) => { emit(o ? 'panel_close' : 'panel_open'); return !o })}>
        <SparkIcon />
        {open ? 'Close co-pilot' : 'Ask co-pilot'}
      </button>

      {open && (
        <div className="cp-panel" style={pos} role="dialog" aria-label={headerTitle}>
          <div className="cp-head">
            <div className="cp-ava" aria-hidden="true">
              ✦
            </div>
            <div className="cp-who">
              <b>{headerTitle}</b>
              <span className="cp-status">
                <i aria-hidden="true" />
                Online · replies instantly
              </span>
            </div>
            <button
              className="cp-headbtn cp-gear"
              aria-label="Settings"
              aria-expanded={settingsOpen}
              onClick={() => setSettingsOpen((o) => !o)}
            >
              <GearIcon />
            </button>
            <button className="cp-headbtn cp-close" aria-label="Close" onClick={() => { emit('panel_close'); setOpen(false) }}>
              ×
            </button>

            {settingsOpen && (
              <div className="cp-settings" role="menu">
                <div className="cp-shead">Theme</div>
                {THEMES.map((t) => (
                  <button
                    key={t.id}
                    className="cp-theme-opt"
                    role="menuitemradio"
                    aria-checked={t.id === theme}
                    onClick={() => pickTheme(t.id)}
                  >
                    <span className="sw" style={{ background: t.swatch }} />
                    {t.label}
                    {t.id === theme && (
                      <span className="ck" aria-hidden="true">
                        ✓
                      </span>
                    )}
                  </button>
                ))}
                <div className="cp-shead">Size</div>
                <div className="cp-sizes" role="group" aria-label="Chat size">
                  {SIZES.map((sz) => (
                    <button
                      key={sz.id}
                      className="cp-size-opt"
                      data-sz={sz.id}
                      role="menuitemradio"
                      aria-checked={sz.id === size}
                      aria-label={sz.label}
                      onClick={() => pickSize(sz.id)}
                    >
                      <span className="cp-size-a" aria-hidden="true">
                        A
                      </span>
                      <span className="cp-size-lbl">{sz.label}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="cp-body">
            {empty && (
              <div className="cp-row cp-bot">
                <div className="cp-bavatar" aria-hidden="true">
                  ✦
                </div>
                <div className="cp-bubble">Hi! Ask me about your account, or I can help you get things done.</div>
              </div>
            )}

            {state.turns.map((turn, i) => {
              if (turn.role === 'user') {
                return (
                  <div key={i} className="cp-row cp-me">
                    <div className="cp-bubble" style={{ whiteSpace: 'pre-wrap' }}>
                      {turn.text}
                    </div>
                  </div>
                )
              }
              const inner =
                turn.role === 'assistant-cancelled' ? (
                  <CancelledTurn />
                ) : turn.role === 'assistant-ui-step' ? (
                  <div className="cp-bubble">✓ {turn.text}</div>
                ) : turn.role === 'assistant-streaming' ? (
                  <StreamingAnswer text={turn.text} />
                ) : (
                  <AgentResultView
                    result={turn.result}
                    live={i === lastTurnIndex}
                    pending={pending}
                    verifyCode={verifyCode}
                    onVerifyCodeChange={setVerifyCode}
                    onConfirm={handleConfirm}
                    onRevise={handleRevise}
                    onVerify={handleVerify}
                    onCancel={handleCancel}
                    onHighlight={highlightTargets}
                  />
                )
              return (
                <div key={i} className="cp-row cp-bot">
                  <div className="cp-bavatar" aria-hidden="true">
                    ✦
                  </div>
                  <div className="cp-content">{inner}</div>
                </div>
              )
            })}

            {pending && <ProgressDots />}

            {state.status === 'error' && state.error && (
              <p role="alert" className="cp-error">
                {state.error.message} ({state.error.code})
              </p>
            )}
          </div>

          {empty && (
            <div className="cp-chips">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="cp-chip" onClick={() => setDraft(s)}>
                  {s}
                </button>
              ))}
            </div>
          )}

          <div className="cp-foot">
            <div className="cp-composer">
              <textarea
                className="cp-input"
                rows={1}
                value={draft}
                disabled={pending}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={onComposerKey}
                placeholder="Ask something…"
              />
              <button
                className="cp-send"
                aria-label="Send"
                disabled={pending || !draft.trim()}
                onClick={handleSend}
              >
                <SendIcon />
                <span className="cp-sronly">Send</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
