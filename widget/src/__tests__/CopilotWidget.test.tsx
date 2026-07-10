import '@testing-library/jest-dom/vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/preact'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { CopilotWidget } from '../CopilotWidget'
import { persistChat, rehydrateChat } from '../chat-store'
import type { ApiClient, StreamHandlers } from '../api'
import type { AgentResult, HostContext } from '../types'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'https://host.example/page' }

// The widget now persists to a cookie on every settle; clear it so a transcript
// written by one test never rehydrates into the next test's fresh mount.
beforeEach(() => {
  document.cookie = '__copilot_chat__=; Path=/; Max-Age=0'
})

function renderWidget(api: ApiClient, props: { accent?: string; position?: string; title?: string } = {}) {
  render(<CopilotWidget api={api} hostContext={hostContext} {...props} />)
  fireEvent.click(screen.getByRole('button', { name: 'Ask co-pilot' }))
}

// Resolves immediately by invoking onResult, ignoring onToken — the non-streaming-equivalent
// shape most tests need from chatStream.
function resultOnlyChatStream(result: AgentResult): ApiClient['chatStream'] {
  return async (_msg, _ctx, handlers) => handlers.onResult(result)
}

describe('CopilotWidget cancel', () => {
  it('resolves only the live confirmation prompt on Cancel, leaving prior answered turns intact', async () => {
    const api: ApiClient = {
      chat: vi.fn(),
      confirm: vi.fn(),
      chatStream: vi
        .fn()
        .mockImplementationOnce(resultOnlyChatStream({ status: 'answered', answer: 'first answer' }))
        .mockImplementationOnce(
          resultOnlyChatStream({
            status: 'needs_confirmation',
            plan: { action_name: 'delete_account', action_args: {}, sensitivity: 'L2', plan_id: 'plan-1' },
          }),
        ),
    }

    renderWidget(api)

    fireEvent.change(screen.getByPlaceholderText('Ask something…'), { target: { value: 'question one' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(screen.getByText('first answer')).toBeInTheDocument())

    fireEvent.change(screen.getByPlaceholderText('Ask something…'), { target: { value: 'delete my account' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Confirm' })).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(screen.getByText('first answer')).toBeInTheDocument()
    expect(screen.getByText('Request cancelled.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm' })).not.toBeInTheDocument()
    expect(api.confirm).not.toHaveBeenCalled()
  })
})

function sendMessage(text: string): void {
  fireEvent.change(screen.getByPlaceholderText('Ask something…'), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
}

describe('CopilotWidget streaming', () => {
  it('renders token deltas incrementally as the pending assistant message', async () => {
    let handlers: StreamHandlers | undefined
    const chatStream = vi.fn((_msg: string, _ctx: HostContext, h: StreamHandlers) => {
      handlers = h
      return new Promise<void>(() => {})
    })
    const api: ApiClient = { chat: vi.fn(), confirm: vi.fn(), chatStream }

    renderWidget(api)
    sendMessage('hi')
    await waitFor(() => expect(handlers).toBeDefined())

    act(() => handlers!.onToken('Hel'))
    act(() => handlers!.onToken('lo'))

    await waitFor(() => expect(screen.getByText('Hello')).toBeInTheDocument())
  })

  it('discards the streamed draft and renders the authoritative result once it arrives', async () => {
    let handlers: StreamHandlers | undefined
    const chatStream = vi.fn((_msg: string, _ctx: HostContext, h: StreamHandlers) => {
      handlers = h
      return new Promise<void>(() => {})
    })
    const api: ApiClient = { chat: vi.fn(), confirm: vi.fn(), chatStream }

    renderWidget(api)
    sendMessage('hi')
    await waitFor(() => expect(handlers).toBeDefined())

    act(() => handlers!.onToken('draft answer'))
    await waitFor(() => expect(screen.getByText('draft answer')).toBeInTheDocument())

    act(() => handlers!.onResult({ status: 'answered', answer: 'final answer' }))

    await waitFor(() => expect(screen.getByText('final answer')).toBeInTheDocument())
    expect(screen.queryByText('draft answer')).not.toBeInTheDocument()
  })

  it('renders incomplete/malformed markdown deltas without throwing', async () => {
    let handlers: StreamHandlers | undefined
    const chatStream = vi.fn((_msg: string, _ctx: HostContext, h: StreamHandlers) => {
      handlers = h
      return new Promise<void>(() => {})
    })
    const api: ApiClient = { chat: vi.fn(), confirm: vi.fn(), chatStream }

    renderWidget(api)
    sendMessage('hi')
    await waitFor(() => expect(handlers).toBeDefined())

    expect(() => {
      act(() => handlers!.onToken('**unterminated bold'))
      act(() => handlers!.onToken(' and [broken link](http'))
      act(() => handlers!.onToken(' and ```unterminated fence'))
    }).not.toThrow()

    act(() => handlers!.onResult({ status: 'answered', answer: 'done' }))
    await waitFor(() => expect(screen.getByText('done')).toBeInTheDocument())
  })

  it('rehydrates a prior conversation from the cookie on mount, idle and spinner-free', async () => {
    persistChat('s', [
      { role: 'user', text: 'earlier question' },
      { role: 'assistant', result: { status: 'answered', answer: 'earlier answer' } },
    ])
    const api: ApiClient = { chat: vi.fn(), confirm: vi.fn(), chatStream: vi.fn() }

    renderWidget(api)

    // Prior transcript is on screen before any new send, with no pending spinner…
    expect(screen.getByText('earlier answer')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Ask something…')).not.toBeDisabled()
    // …and mounting never issued a request (no auto-send).
    expect(api.chatStream).not.toHaveBeenCalled()
  })

  it('persists the exchange to the cookie once it settles to idle', async () => {
    const api: ApiClient = {
      chat: vi.fn(),
      confirm: vi.fn(),
      chatStream: vi.fn(resultOnlyChatStream({ status: 'answered', answer: 'settled answer' })),
    }

    renderWidget(api)
    sendMessage('a question')
    await waitFor(() => expect(screen.getByText('settled answer')).toBeInTheDocument())

    const saved = rehydrateChat('s')
    expect(saved).not.toBeNull()
    expect(JSON.stringify(saved)).toContain('settled answer')
  })

  it('aborts the in-flight stream signal when the widget unmounts mid-stream', async () => {
    let capturedSignal: AbortSignal | undefined
    const chatStream = vi.fn((_msg: string, _ctx: HostContext, _h: StreamHandlers, signal: AbortSignal) => {
      capturedSignal = signal
      return new Promise<void>(() => {})
    })
    const api: ApiClient = { chat: vi.fn(), confirm: vi.fn(), chatStream }

    const { unmount } = render(<CopilotWidget api={api} hostContext={hostContext} />)
    fireEvent.click(screen.getByRole('button', { name: 'Ask co-pilot' }))
    sendMessage('hi')

    await waitFor(() => expect(capturedSignal).toBeDefined())
    expect(capturedSignal!.aborted).toBe(false)

    unmount()

    expect(capturedSignal!.aborted).toBe(true)
  })
})
