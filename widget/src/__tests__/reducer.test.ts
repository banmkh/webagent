import { describe, expect, it } from 'vitest'
import { initialState, reducer } from '../reducer'
import type { AgentResult, ApiError } from '../types'

describe('reducer', () => {
  it('starts idle with no turns', () => {
    expect(initialState).toEqual({ turns: [], status: 'idle' })
  })

  it('send appends a user turn and sets status pending', () => {
    const state = reducer(initialState, { type: 'send', text: 'hello' })

    expect(state.turns).toEqual([{ role: 'user', text: 'hello' }])
    expect(state.status).toBe('pending')
  })

  it('receive appends an assistant turn and returns to idle', () => {
    const result: AgentResult = { status: 'answered', answer: 'hi there' }
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })

    const state = reducer(afterSend, { type: 'receive', result })

    expect(state.turns).toEqual([
      { role: 'user', text: 'hello' },
      { role: 'assistant', result },
    ])
    expect(state.status).toBe('idle')
  })

  it('confirmSent sets status pending without changing turns', () => {
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })
    const afterReceive = reducer(afterSend, {
      type: 'receive',
      result: { status: 'needs_confirmation', plan: { action_name: 'a', action_args: {}, sensitivity: 'L2', plan_id: 'p1' } },
    })

    const state = reducer(afterReceive, { type: 'confirmSent' })

    expect(state.status).toBe('pending')
    expect(state.turns).toEqual(afterReceive.turns)
  })

  it('error sets status error and stores the ApiError', () => {
    const error: ApiError = { code: 'network_error', message: 'Could not reach co-pilot' }

    const state = reducer(initialState, { type: 'error', error })

    expect(state.status).toBe('error')
    expect(state.error).toEqual(error)
  })

  it('send clears a previous error', () => {
    const errored = reducer(initialState, { type: 'error', error: { code: 'x', message: 'y' } })

    const state = reducer(errored, { type: 'send', text: 'again' })

    expect(state.error).toBeUndefined()
    expect(state.status).toBe('pending')
  })

  it('cancel appends a cancelled turn, preserves prior turns, and returns to idle', () => {
    const afterSend = reducer(initialState, { type: 'send', text: 'delete my account' })
    const afterConfirmation = reducer(afterSend, {
      type: 'receive',
      result: { status: 'needs_confirmation', plan: { action_name: 'delete_account', action_args: {}, sensitivity: 'L2', plan_id: 'p1' } },
    })
    const afterConfirmSent = reducer(afterConfirmation, { type: 'confirmSent' })

    const state = reducer(afterConfirmSent, { type: 'cancel' })

    expect(state.turns).toEqual([...afterConfirmation.turns, { role: 'assistant-cancelled' }])
    expect(state.status).toBe('idle')
    expect(state.error).toBeUndefined()
  })

  it('reset returns to initialState', () => {
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })

    const state = reducer(afterSend, { type: 'reset' })

    expect(state).toEqual(initialState)
  })

  it('load replaces the transcript with a restored one and settles to idle', () => {
    const restored = [
      { role: 'user', text: 'earlier question' },
      { role: 'assistant', result: { status: 'answered', answer: 'earlier answer' } },
    ] as const
    const afterSend = reducer(initialState, { type: 'send', text: 'mid-flight' })

    const state = reducer(afterSend, { type: 'load', turns: [...restored] })

    expect(state.turns).toEqual([...restored])
    expect(state.status).toBe('idle')
    expect(state.error).toBeUndefined()
  })

  it('streamToken creates a new assistant-streaming turn on the first delta', () => {
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })

    const state = reducer(afterSend, { type: 'streamToken', text: 'Hi' })

    expect(state.turns).toEqual([
      { role: 'user', text: 'hello' },
      { role: 'assistant-streaming', text: 'Hi' },
    ])
  })

  it('streamToken accumulates deltas onto the same streaming turn', () => {
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })
    const afterFirst = reducer(afterSend, { type: 'streamToken', text: 'Hi' })

    const state = reducer(afterFirst, { type: 'streamToken', text: ' there' })

    expect(state.turns).toEqual([
      { role: 'user', text: 'hello' },
      { role: 'assistant-streaming', text: 'Hi there' },
    ])
  })

  it('receive after streamed tokens replaces the streaming turn in place (authoritative result)', () => {
    const result: AgentResult = { status: 'answered', answer: 'the real answer' }
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })
    const afterTokens = reducer(afterSend, { type: 'streamToken', text: 'partial guess' })

    const state = reducer(afterTokens, { type: 'receive', result })

    expect(state.turns).toEqual([
      { role: 'user', text: 'hello' },
      { role: 'assistant', result },
    ])
    expect(state.status).toBe('idle')
  })

  it('receive with no prior streaming turn still appends a new assistant turn (non-streaming path)', () => {
    const result: AgentResult = { status: 'answered', answer: 'hi there' }
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })

    const state = reducer(afterSend, { type: 'receive', result })

    expect(state.turns).toEqual([
      { role: 'user', text: 'hello' },
      { role: 'assistant', result },
    ])
  })

  it('error after streamed tokens drops the partial streaming turn (matches non-streaming failure behavior)', () => {
    const error: ApiError = { code: 'guardrail', message: 'blocked' }
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })
    const afterTokens = reducer(afterSend, { type: 'streamToken', text: 'partial' })

    const state = reducer(afterTokens, { type: 'error', error })

    expect(state.turns).toEqual([{ role: 'user', text: 'hello' }])
    expect(state.status).toBe('error')
    expect(state.error).toEqual(error)
  })

  it('error with no streaming turn leaves turns untouched (regression)', () => {
    const afterSend = reducer(initialState, { type: 'send', text: 'hello' })
    const afterReceive = reducer(afterSend, {
      type: 'receive',
      result: { status: 'answered', answer: 'hi' },
    })

    const state = reducer(afterReceive, { type: 'error', error: { code: 'x', message: 'y' } })

    expect(state.turns).toEqual(afterReceive.turns)
  })
})

describe('reducer DOM-agent', () => {
  it('uiStep -> running_ui; receive -> idle', () => {
    const s1 = reducer(reducer(initialState, { type: 'send', text: 'go' }), { type: 'uiStep', text: 'clicked "Add"' })
    expect(s1.status).toBe('running_ui')
    expect(s1.turns[s1.turns.length - 1]).toEqual({ role: 'assistant-ui-step', text: 'clicked "Add"' })
    const s2 = reducer(s1, { type: 'receive', result: { status: 'done', answer: 'ok' } })
    expect(s2.status).toBe('idle')
  })
})
