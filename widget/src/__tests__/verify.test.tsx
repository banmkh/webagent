import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/preact'
import { describe, expect, it, vi } from 'vitest'
import { CopilotWidget } from '../CopilotWidget'
import type { ApiClient } from '../api'
import type { AgentResult, HostContext } from '../types'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'https://host.example/page' }

const verification: AgentResult = {
  status: 'needs_verification',
  plan: {
    action_name: 'set_discount',
    action_args: { title: 'darkforest2', discount_percent: 35 },
    sensitivity: '3',
    plan_id: 'plan-l3',
    consequences: ['Change the sale discount on your game'],
    verification_required: true,
    verification_channel: 'host_delivered',
  },
}

function widgetWithVerifyCard(confirm: ApiClient['confirm']) {
  const api: ApiClient = {
    chat: vi.fn(),
    confirm,
    revise: vi.fn(),
    chatStream: async (_msg, _ctx, handlers) => handlers.onResult(verification),
  }
  render(<CopilotWidget api={api} hostContext={hostContext} />)
  fireEvent.click(screen.getByRole('button', { name: /Ask co-pilot/ }))
  fireEvent.change(screen.getByPlaceholderText('Ask something…'), { target: { value: 'sale please' } })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
}

function typeCodeAndVerify(code: string) {
  fireEvent.change(screen.getByPlaceholderText('Verification code'), { target: { value: code } })
  fireEvent.click(screen.getByRole('button', { name: 'Verify' }))
}

describe('L3 verify card retry semantics', () => {
  it('shows the host-delivered hint on the card', async () => {
    widgetWithVerifyCard(vi.fn())
    await waitFor(() => expect(screen.getByRole('button', { name: 'Verify' })).toBeInTheDocument())
    expect(screen.getByText(/one-time code to you through this site/)).toBeInTheDocument()
  })

  it('keeps the card live after a wrong code (verification_failed) so the user can retry', async () => {
    const confirm = vi
      .fn()
      .mockResolvedValueOnce({ status: 'blocked', refusal_code: 'verification_failed' })
      .mockResolvedValueOnce({ status: 'execute', tool_name: 'set_discount', args: {}, plan_id: 'plan-l3', chain: false })
    widgetWithVerifyCard(confirm)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Verify' })).toBeInTheDocument())

    typeCodeAndVerify('000001')
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('verification_failed'))
    expect(screen.getByRole('button', { name: 'Verify' })).toBeInTheDocument()

    typeCodeAndVerify('086284')
    await waitFor(() => expect(confirm).toHaveBeenCalledTimes(2))
    expect(confirm).toHaveBeenLastCalledWith('plan-l3', hostContext, '086284')
  })

  it('retires the card on verification_locked', async () => {
    const confirm = vi.fn().mockResolvedValue({ status: 'blocked', refusal_code: 'verification_locked' })
    widgetWithVerifyCard(confirm)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Verify' })).toBeInTheDocument())
    typeCodeAndVerify('000001')
    await waitFor(() => expect(screen.getByText(/verification_locked/)).toBeInTheDocument())
    expect(screen.queryByRole('button', { name: 'Verify' })).not.toBeInTheDocument()
  })
})
