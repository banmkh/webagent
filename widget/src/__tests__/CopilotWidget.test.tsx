import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/preact'
import { describe, expect, it, vi } from 'vitest'
import { CopilotWidget } from '../CopilotWidget'
import type { ApiClient } from '../api'
import type { HostContext } from '../types'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'https://host.example/page' }

function renderWidget(api: ApiClient) {
  render(<CopilotWidget api={api} hostContext={hostContext} />)
  fireEvent.click(screen.getByRole('button', { name: 'Ask co-pilot' }))
}

describe('CopilotWidget cancel', () => {
  it('resolves only the live confirmation prompt on Cancel, leaving prior answered turns intact', async () => {
    const api: ApiClient = {
      chat: vi
        .fn()
        .mockResolvedValueOnce({ status: 'answered', answer: 'first answer' })
        .mockResolvedValueOnce({
          status: 'needs_confirmation',
          plan: { action_name: 'delete_account', action_args: {}, sensitivity: 'L2', plan_id: 'plan-1' },
        }),
      confirm: vi.fn(),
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
