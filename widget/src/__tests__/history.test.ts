import { describe, expect, it } from 'vitest'
import { distillHistory, distillResult } from '../history'
import type { Turn } from '../reducer'
import type { AgentResult } from '../types'

describe('distillResult', () => {
  it('returns the answer for an answered turn', () => {
    expect(distillResult({ status: 'answered', answer: 'the price is $20' })).toBe('the price is $20')
  })

  it('marks a proposed action by name only', () => {
    const r: AgentResult = {
      status: 'needs_confirmation',
      plan: { action_name: 'purchase_game', action_args: {}, sensitivity: 'L2', plan_id: 'p1' },
    }
    expect(distillResult(r)).toBe('[proposed action: purchase_game]')
  })

  it('NEVER serializes step.result (PII in the host-API body must not leak)', () => {
    const r: AgentResult = {
      status: 'executed',
      result: {
        steps: [
          {
            action: 'list_owned',
            status_code: 200,
            ok: true,
            result: { email: 'victim@example.com', ssn: '123-45-6789', games: ['secret'] },
          },
        ],
      },
    }
    const out = distillResult(r)
    expect(out).toBe('[completed action: list_owned]')
    expect(out).not.toContain('victim@example.com')
    expect(out).not.toContain('123-45-6789')
    expect(out).not.toContain('secret')
  })

  it('omits refused / blocked / needs_clarification turns', () => {
    expect(distillResult({ status: 'refused', refusal_code: 'role_not_permitted' })).toBeNull()
    expect(distillResult({ status: 'blocked', refusal_code: 'guardrail' })).toBeNull()
    expect(distillResult({ status: 'needs_clarification', question: 'which one?' })).toBeNull()
  })
})

describe('distillHistory', () => {
  const turns: Turn[] = [
    { role: 'user', text: 'show me action games' },
    { role: 'assistant', result: { status: 'executed', result: { steps: [{ action: 'list_games', status_code: 200, ok: true }] } } },
    { role: 'user', text: 'buy the second one' },
    { role: 'assistant-streaming', text: 'thinking…' },
    { role: 'assistant-cancelled' },
  ]

  it('excludes streaming and cancelled turns', () => {
    const out = distillHistory(turns, 10, 400)
    expect(out.every((t) => t.text !== 'thinking…')).toBe(true)
    expect(out).toEqual([
      { role: 'user', text: 'show me action games' },
      { role: 'assistant', text: '[completed action: list_games]' },
      { role: 'user', text: 'buy the second one' },
    ])
  })

  it('keeps only the last N distillable turns', () => {
    const out = distillHistory(turns, 1, 400)
    expect(out).toEqual([{ role: 'user', text: 'buy the second one' }])
  })

  it('clamps each turn text to maxChars', () => {
    const long: Turn[] = [{ role: 'user', text: 'x'.repeat(999) }]
    expect(distillHistory(long, 3, 10)[0].text).toHaveLength(10)
  })

  it('returns [] when maxTurns is 0 (kill switch)', () => {
    expect(distillHistory(turns, 0, 400)).toEqual([])
  })
})
