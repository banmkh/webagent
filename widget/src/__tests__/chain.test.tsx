import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/preact'
import { describe, expect, it } from 'vitest'
import type { AgentResult, Plan } from '../types'
import { AgentResultView } from '../messages'

const noop = () => {}
const plan: Plan = { action_name: 'create_game', action_args: { title: 'darkforest' }, sensitivity: '2', plan_id: 'p1' }

function view(result: AgentResult) {
  return render(
    <AgentResultView result={result} live={true} pending={false} verifyCode="" onVerifyCodeChange={noop} onConfirm={noop} onVerify={noop} onRevise={noop} onCancel={noop} />,
  )
}

describe('chained confirm cards', () => {
  it('shows the "more steps follow" note when chain is true', () => {
    view({ status: 'needs_confirmation', plan, chain: true })
    expect(screen.getByText(/More steps follow/)).toBeInTheDocument()
  })

  it('shows the note on a verification card too', () => {
    view({ status: 'needs_verification', plan: { ...plan, sensitivity: '3', consequences: ['x'] }, chain: true })
    expect(screen.getByText(/More steps follow/)).toBeInTheDocument()
  })

  it('omits the note when chain is false or absent', () => {
    view({ status: 'needs_confirmation', plan, chain: false })
    expect(screen.queryByText(/More steps follow/)).not.toBeInTheDocument()
    view({ status: 'needs_confirmation', plan })
    expect(screen.queryByText(/More steps follow/)).not.toBeInTheDocument()
  })
})

describe('verification hint', () => {
  const l3 = { ...plan, sensitivity: '3', consequences: ['x'] }
  it('tells the user the code was delivered by the site', () => {
    view({ status: 'needs_verification', plan: { ...l3, verification_channel: 'host_delivered' } })
    expect(screen.getByText(/one-time code to you through this site/)).toBeInTheDocument()
  })
  it('stays silent for the dev stub', () => {
    view({ status: 'needs_verification', plan: { ...l3, verification_channel: 'dev_code' } })
    expect(screen.queryByText(/one-time code/)).not.toBeInTheDocument()
  })
})

