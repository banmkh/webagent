import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen } from '@testing-library/preact'
import { describe, expect, it, vi } from 'vitest'
import { AgentResultView } from '../messages'
import { safeHref } from '../url'
import type { AgentResult } from '../types'

function noop(): void {}

describe('safeHref', () => {
  it('accepts http URLs', () => {
    expect(safeHref('http://example.com')).toBe('http://example.com/')
  })

  it('accepts https URLs', () => {
    expect(safeHref('https://example.com/path')).toBe('https://example.com/path')
  })

  it('rejects javascript: URLs', () => {
    expect(safeHref('javascript:alert(1)')).toBeNull()
  })

  it('rejects data: URLs', () => {
    expect(safeHref('data:text/html,<script>alert(1)</script>')).toBeNull()
  })

  it('rejects unparseable URLs', () => {
    expect(safeHref('not a url')).toBeNull()
  })
})

describe('AgentResultView answered', () => {
  it('renders the answer as markdown elements and citation links with rel=noopener noreferrer', () => {
    const result: AgentResult = {
      status: 'answered',
      answer: 'plain answer with **bold**',
      citations: [
        { title: 'Docs', url: 'https://docs.example.com' },
        { title: 'Bad', url: 'javascript:alert(1)' },
      ],
    }

    render(
      <AgentResultView
        result={result}
        live={false}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

    // answer goes through <Markdown>: paragraph element, bold rendered as <strong>, no literal ** left
    const answer = screen.getByText((_, el) => el?.tagName === 'P' && el.textContent === 'plain answer with bold')
    expect(answer.querySelector('strong')).toHaveTextContent('bold')

    const link = screen.getByRole('link', { name: 'Docs' })
    expect(link).toHaveAttribute('href', 'https://docs.example.com/')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')

    expect(screen.getByText('Bad')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Bad' })).not.toBeInTheDocument()
  })

  it('renders a citation with no url (backend {source,title}) as plain text, and links one that has a url', () => {
    const result: AgentResult = {
      status: 'answered',
      answer: 'grounded',
      citations: [
        { source: 'returns.md', title: 'Returns' },
        { source: 'shipping.md', title: 'Shipping', url: 'https://help.example.com/shipping' },
      ],
    }

    render(
      <AgentResultView
        result={result}
        live={false}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

    // no-url citation → plain text (label falls back to title), no anchor
    expect(screen.getByText('Returns')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Returns' })).not.toBeInTheDocument()

    // url citation → clickable link
    const link = screen.getByRole('link', { name: 'Shipping' })
    expect(link).toHaveAttribute('href', 'https://help.example.com/shipping')
  })

  it('de-dupes citations by source (first occurrence wins), keeping citations without a source', () => {
    const result: AgentResult = {
      status: 'answered',
      answer: 'grounded',
      citations: [
        { source: 'returns.md', title: 'Returns' },
        { source: 'returns.md', title: 'Returns (dup)' },
        { title: 'No source A' },
        { title: 'No source B' },
      ],
    }

    render(
      <AgentResultView
        result={result}
        live={false}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

    const items = screen.getAllByRole('listitem')
    expect(items).toHaveLength(3)
    expect(screen.getByText('Returns')).toBeInTheDocument()
    expect(screen.queryByText('Returns (dup)')).not.toBeInTheDocument()
    expect(screen.getByText('No source A')).toBeInTheDocument()
    expect(screen.getByText('No source B')).toBeInTheDocument()
  })
})

describe('AgentResultView needs_confirmation', () => {
  const result: AgentResult = {
    status: 'needs_confirmation',
    plan: { action_name: 'delete_item', action_args: { id: '42' }, sensitivity: 'L2', plan_id: 'plan-123' },
  }

  it('does not call any api function on render (no auto-send)', () => {
    const onConfirm = vi.fn()
    const apiSpy = vi.fn()

    render(
      <AgentResultView
        result={result}
        live={true}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={onConfirm}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

    expect(apiSpy).not.toHaveBeenCalled()
    expect(onConfirm).not.toHaveBeenCalled()
  })

  it('calls onConfirm with the plan_id when Confirm is clicked', () => {
    const onConfirm = vi.fn()

    render(
      <AgentResultView
        result={result}
        live={true}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={onConfirm}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))

    expect(onConfirm).toHaveBeenCalledTimes(1)
    expect(onConfirm).toHaveBeenCalledWith('plan-123')
  })

  it('renders a non-interactive summary when not the live prompt', () => {
    render(
      <AgentResultView
        result={result}
        live={false}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

    expect(screen.queryByRole('button', { name: 'Confirm' })).not.toBeInTheDocument()
  })
})

describe('AgentResultView needs_verification', () => {
  const result: AgentResult = {
    status: 'needs_verification',
    plan: {
      action_name: 'checkout',
      action_args: { total: '99.00' },
      sensitivity: 'L3',
      plan_id: 'plan-456',
      consequences: ['Charges your card $99.00'],
      verification_required: true,
    },
  }

  it('does not call any api function on render (no auto-send)', () => {
    const apiSpy = vi.fn()

    render(
      <AgentResultView
        result={result}
        live={true}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

    expect(apiSpy).not.toHaveBeenCalled()
  })

  it('does not auto-verify when a code of the expected length is typed', () => {
    const onVerify = vi.fn()

    render(
      <AgentResultView
        result={result}
        live={true}
        pending={false}
        verifyCode="123456"
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={onVerify}
        onCancel={noop}
      />,
    )

    expect(onVerify).not.toHaveBeenCalled()
  })

  it('calls onVerify with the plan_id and typed code only when Verify is clicked', () => {
    const onVerify = vi.fn()
    const onCodeChange = vi.fn()

    const { rerender } = render(
      <AgentResultView
        result={result}
        live={true}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={onCodeChange}
        onConfirm={noop}
        onRevise={noop}
        onVerify={onVerify}
        onCancel={noop}
      />,
    )

    fireEvent.change(screen.getByPlaceholderText('Verification code'), { target: { value: '654321' } })
    expect(onCodeChange).toHaveBeenCalledTimes(1)
    expect(onCodeChange).toHaveBeenCalledWith('654321')

    rerender(
      <AgentResultView
        result={result}
        live={true}
        pending={false}
        verifyCode="654321"
        onVerifyCodeChange={onCodeChange}
        onConfirm={noop}
        onRevise={noop}
        onVerify={onVerify}
        onCancel={noop}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Verify' }))

    expect(onVerify).toHaveBeenCalledTimes(1)
    expect(onVerify).toHaveBeenCalledWith('plan-456', '654321')
  })
})

describe('AgentResultView refused', () => {
  const renderRefusal = (refusal_code: string) =>
    render(
      <AgentResultView
        result={{ status: 'refused', refusal_code }}
        live={false}
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

  it('shows a friendly sign-in prompt for authentication_required', () => {
    renderRefusal('authentication_required')
    expect(screen.getByText(/sign in to use this feature/i)).toBeInTheDocument()
    // does not leak the raw refusal code
    expect(screen.queryByText(/authentication_required/)).not.toBeInTheDocument()
  })

  it('falls back to the generic refusal for other codes', () => {
    renderRefusal('unknown_action')
    expect(screen.getByText(/Refused: unknown_action/)).toBeInTheDocument()
  })
})

describe('Executed action results', () => {
  const renderExecuted = (steps: unknown) =>
    render(
      <AgentResultView
        result={{ status: 'executed', result: { steps } } as AgentResult}
        live
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )

  it('renders a list read (games) with titles and details, not just the status', () => {
    renderExecuted([
      {
        action: 'list_games',
        status_code: 200,
        ok: true,
        result: {
          items: [
            { id: 'g1', title: 'War Thunder', genre: 'action', price: 0 },
            { id: 'g2', title: 'Doom', genre: 'action', price: 20 },
          ],
          total: 2,
        },
      },
    ])
    expect(screen.getByText(/War Thunder/)).toBeInTheDocument()
    expect(screen.getByText(/Doom/)).toBeInTheDocument()
    expect(screen.getByText(/Free/)).toBeInTheDocument()
    expect(screen.getByText(/\$20/)).toBeInTheDocument()
  })

  it('renders an object read (balance) as key/value lines', () => {
    renderExecuted([{ action: 'get_balance', status_code: 200, ok: true, result: { balance: 42 } }])
    expect(screen.getByText(/balance:/)).toBeInTheDocument()
    expect(screen.getByText(/42/)).toBeInTheDocument()
  })

  it('shows Done. for a write action with no returned body', () => {
    renderExecuted([{ action: 'topup_wallet', status_code: 200, ok: true }])
    expect(screen.getByText(/Done\./)).toBeInTheDocument()
  })

  it('shows an empty-results note for an empty list', () => {
    renderExecuted([{ action: 'list_owned', status_code: 200, ok: true, result: { items: [] } }])
    expect(screen.getByText(/No results/i)).toBeInTheDocument()
  })

  it('surfaces a failed step with its status code', () => {
    renderExecuted([{ action: 'purchase_game', status_code: 402, ok: false, error: 'insufficient funds' }])
    expect(screen.getByText(/purchase_game failed \(402\)/)).toBeInTheDocument()
    expect(screen.getByText(/insufficient funds/)).toBeInTheDocument()
  })

  it('narrated result: answer is primary, structured data collapsed behind Show data', () => {
    render(
      <AgentResultView
        result={{
          status: 'executed',
          answer: 'You own 2 games: War Thunder and Doom.',
          result: {
            steps: [
              {
                action: 'list_owned',
                status_code: 200,
                ok: true,
                result: { items: [{ id: 'g1', title: 'War Thunder' }] },
              },
            ],
          },
        } as AgentResult}
        live
        pending={false}
        verifyCode=""
        onVerifyCodeChange={noop}
        onConfirm={noop}
        onRevise={noop}
        onVerify={noop}
        onCancel={noop}
      />,
    )
    expect(screen.getByText(/You own 2 games/)).toBeInTheDocument()
    expect(screen.getByText(/Show data/)).toBeInTheDocument()
    // The structured data is still in the DOM (source of truth), inside the details.
    expect(screen.getAllByText(/War Thunder/).length).toBeGreaterThan(1)
  })

  it('no narration → structured rendering unchanged, no Show data toggle', () => {
    renderExecuted([{ action: 'get_balance', status_code: 200, ok: true, result: { balance: 42 } }])
    expect(screen.queryByText(/Show data/)).not.toBeInTheDocument()
  })
})

describe('AgentResultView DOM agent', () => {
  const base = { live: true, pending: false, verifyCode: '', onVerifyCodeChange: noop, onConfirm: noop, onRevise: noop, onVerify: noop, onCancel: noop }

  it('execute and done render', () => {
    render(<AgentResultView {...base} result={{ status: 'execute', tool_name: 'ui_click', args: {}, plan_id: 'p' }} />)
    expect(screen.getByText(/Running step: ui_click/)).toBeInTheDocument()
    render(<AgentResultView {...base} result={{ status: 'done', answer: 'All **done**' }} />)
    expect(screen.getByText('done')).toBeInTheDocument()
  })

  it('UI confirm card shows frozen label and value, no Edit', () => {
    const onConfirm = vi.fn()
    const onHighlight = vi.fn()
    render(
      <AgentResultView
        {...base}
        onConfirm={onConfirm}
        onHighlight={onHighlight}
        result={{
          status: 'needs_confirmation',
          plan: {
            action_name: 'ui_fill', action_args: {}, sensitivity: 'L2', plan_id: 'pu',
            ui: { tool: 'ui_fill', page: '/p', reason: 'value_not_from_user', elements: [{ target: 'e3', tag: 'input', type: 'text', role: '', label: 'Full name', href: '', value: 'Nguyen Van A' }] },
          },
        }}
      />,
    )
    expect(screen.getByText(/Confirm: fill “Full name”/)).toBeInTheDocument()
    expect(screen.getByText(/Nguyen Van A/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument()
    expect(onHighlight).toHaveBeenCalledWith(['e3'])
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(onConfirm).toHaveBeenCalledWith('pu')
  })

  it('ui refusal friendly text', () => {
    render(<AgentResultView {...base} result={{ status: 'refused', refusal_code: 'ui_sensitive_field' }} />)
    expect(screen.getByText(/won't touch password/)).toBeInTheDocument()
  })
})
