import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/preact'
import { describe, expect, it, vi } from 'vitest'
import { CopilotWidget } from '../CopilotWidget'
import type { ApiClient } from '../api'
import type { AgentResult, HostContext, Plan } from '../types'
import { AgentResultView } from '../messages'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'https://host.example/page' }

const noop = () => {}

function plan(overrides: Partial<Plan> = {}): Plan {
  return {
    action_name: 'update_profile',
    action_args: { display_name: 'Neo' },
    sensitivity: '2',
    plan_id: 'plan-1',
    editable_args: [
      { name: 'display_name', required: false },
      { name: 'email', required: false },
    ],
    ...overrides,
  }
}

function confirmation(p: Plan): AgentResult {
  return { status: 'needs_confirmation', plan: p }
}

function resultOnlyChatStream(result: AgentResult): ApiClient['chatStream'] {
  return async (_msg, _ctx, handlers) => handlers.onResult(result)
}

function sendMessage(text: string): void {
  fireEvent.change(screen.getByPlaceholderText('Ask something…'), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
}

describe('confirm-card edit form (AgentResultView level)', () => {
  it('opens prefilled inputs from editable_args and submits edited values via onRevise', () => {
    const onRevise = vi.fn()
    render(
      <AgentResultView
        result={confirmation(plan()) as Extract<AgentResult, { status: 'needs_confirmation' }>}
        live={true}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onVerify={noop}
        onRevise={onRevise}
        onCancel={noop}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
    const nameInput = screen.getByLabelText('display_name') as HTMLInputElement
    expect(nameInput.value).toBe('Neo')

    fireEvent.change(nameInput, { target: { value: 'Trinity' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    // Cleared/never-set optional args (email) are omitted, edited ones included.
    expect(onRevise).toHaveBeenCalledWith('plan-1', { display_name: 'Trinity' })
  })

  it('preserves the original numeric type of an edited arg', () => {
    const onRevise = vi.fn()
    const p = plan({
      action_name: 'create_game',
      action_args: { title: 'darkforest', price: 60 },
      editable_args: [
        { name: 'title', required: true },
        { name: 'price', required: false },
      ],
    })
    render(
      <AgentResultView
        result={confirmation(p) as Extract<AgentResult, { status: 'needs_confirmation' }>}
        live={true}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onVerify={noop}
        onRevise={onRevise}
        onCancel={noop}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
    fireEvent.change(screen.getByLabelText('price'), { target: { value: '65' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(onRevise).toHaveBeenCalledWith('plan-1', { title: 'darkforest', price: 65 })
  })

  it('disables Save while a required field is empty', () => {
    const onRevise = vi.fn()
    const p = plan({
      action_args: { title: 'darkforest' },
      editable_args: [{ name: 'title', required: true }],
    })
    render(
      <AgentResultView
        result={confirmation(p) as Extract<AgentResult, { status: 'needs_confirmation' }>}
        live={true}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onVerify={noop}
        onRevise={onRevise}
        onCancel={noop}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
    fireEvent.change(screen.getByLabelText('title *'), { target: { value: '' } })
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
  })
})

describe('CopilotWidget revise flow', () => {
  function widgetWithLiveCard(revise: ApiClient['revise']): ApiClient {
    const api: ApiClient = {
      chat: vi.fn(),
      confirm: vi.fn(),
      revise: revise as ReturnType<typeof vi.fn>,
      chatStream: vi.fn().mockImplementation(resultOnlyChatStream(confirmation(plan()))),
    }
    render(<CopilotWidget api={api} hostContext={hostContext} />)
    fireEvent.click(screen.getByRole('button', { name: 'Ask co-pilot' }))
    sendMessage('rename me')
    return api
  }

  it('replaces the live card with the revised plan and renders the old one inert', async () => {
    const revised = confirmation(
      plan({ plan_id: 'plan-2', action_args: { display_name: 'Trinity' }, revised_from: 'plan-1' }),
    )
    const revise = vi.fn().mockResolvedValue(revised)
    widgetWithLiveCard(revise)

    await waitFor(() => expect(screen.getByRole('button', { name: 'Edit' })).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
    fireEvent.change(screen.getByLabelText('display_name'), { target: { value: 'Trinity' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => expect(screen.getByText('Trinity')).toBeInTheDocument())
    expect(revise).toHaveBeenCalledWith('plan-1', hostContext, { display_name: 'Trinity' })
    // Old card is superseded: rendered as the inert non-live summary line.
    expect(screen.getByText('Confirmation requested: update_profile')).toBeInTheDocument()
    // The new card is the interactive one.
    expect(screen.getByRole('button', { name: 'Confirm' })).toBeInTheDocument()
  })

  it('keeps the original card live and shows an error banner when the edit is refused', async () => {
    const revise = vi.fn().mockResolvedValue({ status: 'refused', refusal_code: 'invalid_args' })
    widgetWithLiveCard(revise)

    await waitFor(() => expect(screen.getByRole('button', { name: 'Edit' })).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('invalid_args'))
    // The edit form stays open so the user can fix the input; Back returns to the
    // still-live card (the original plan was not consumed server-side).
    fireEvent.click(screen.getByRole('button', { name: 'Back' }))
    expect(screen.getByRole('button', { name: 'Confirm' })).toBeInTheDocument()
  })
})
