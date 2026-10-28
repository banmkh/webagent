import { beforeEach, describe, expect, it } from 'vitest'
import type { Turn } from '../reducer'
import { clearPersistedTurns, loadTurns, persistTurns } from '../persistence'

const keyFor = (u: string) => `copilot_chat:${u}`

beforeEach(() => {
  localStorage.clear()
})

const userTurn = (text: string): Turn => ({ role: 'user', text })
const answerTurn = (answer: string): Turn => ({
  role: 'assistant',
  result: { status: 'answered', answer },
})

describe('persistTurns / loadTurns (per-user keys)', () => {
  it('round-trips a transcript for the same user_ref', () => {
    const turns: Turn[] = [userTurn('hi'), answerTurn('hello there')]
    persistTurns('alice', turns)

    expect(loadTurns('alice')).toEqual(turns)
  })

  it('keeps each user’s history in its own entry — no cross-account leak', () => {
    persistTurns('alice', [userTurn('alice secret')])
    persistTurns('bob', [userTurn('bob stuff')])

    expect(loadTurns('alice')).toEqual([userTurn('alice secret')])
    expect(loadTurns('bob')).toEqual([userTurn('bob stuff')])
  })

  it('does NOT destroy one user’s history when another is stored (logout/login survival)', () => {
    persistTurns('bob', [userTurn('bob history')])
    // simulate: bob logs out (guest becomes active + writes its own empty entry)
    persistTurns('guest-123', [])
    // bob's transcript is still intact and restorable on re-login
    expect(loadTurns('bob')).toEqual([userTurn('bob history')])
  })

  it('returns [] for a user with nothing stored', () => {
    persistTurns('alice', [userTurn('hi')])
    expect(loadTurns('bob')).toEqual([])
  })

  it('drops transient assistant-streaming turns', () => {
    const turns: Turn[] = [userTurn('hi'), { role: 'assistant-streaming', text: 'typ…' }]
    persistTurns('alice', turns)

    expect(loadTurns('alice')).toEqual([userTurn('hi')])
  })

  it('persists under the per-user key in local storage', () => {
    persistTurns('alice', [userTurn('hi')])
    expect(localStorage.getItem(keyFor('alice'))).not.toBeNull()
  })
})

describe('large transcripts (previously lost to the ~4KB cookie cap)', () => {
  it('round-trips a transcript far larger than 4KB with no trimming', () => {
    const big = (i: number): Turn => answerTurn(`turn-${i}-` + 'x'.repeat(500))
    const turns: Turn[] = []
    for (let i = 0; i < 40; i += 1) turns.push(userTurn(`q${i}`), big(i))
    persistTurns('alice', turns)

    expect(loadTurns('alice')).toEqual(turns)
  })
})

describe('clearPersistedTurns', () => {
  it('removes only the named user’s transcript', () => {
    persistTurns('alice', [userTurn('a')])
    persistTurns('bob', [userTurn('b')])
    clearPersistedTurns('alice')

    expect(loadTurns('alice')).toEqual([])
    expect(loadTurns('bob')).toEqual([userTurn('b')])
    expect(localStorage.getItem(keyFor('alice'))).toBeNull()
  })
})

describe('persistTurns DOM-agent redaction', () => {
  it('ui values stripped', () => {
    const turns: Turn[] = [
      {
        role: 'assistant',
        result: {
          status: 'needs_confirmation',
          plan: {
            action_name: 'ui_fill', action_args: { fields: [{ target: 'e1', value: 'secret-xyz' }] }, sensitivity: 'L2', plan_id: 'p',
            ui: { tool: 'ui_fill', page: '/', reason: 'value_not_from_user', elements: [{ target: 'e1', tag: 'input', type: 'text', role: '', label: 'Name', href: '', value: 'secret-xyz' }] },
          },
        },
      },
      { role: 'assistant', result: { status: 'execute', tool_name: 'ui_fill', args: { fields: [{ target: 'e1', value: 'secret-xyz' }] }, plan_id: 'p' } },
    ]
    persistTurns('alice', turns)
    const raw = localStorage.getItem(keyFor('alice'))!
    expect(raw).not.toContain('secret-xyz')
    expect(raw).toContain('"label":"Name"')
  })
})

describe('persistTurns ui consequences', () => {
  it('drops consequences on ui plans', () => {
    persistTurns('bob', [
      {
        role: 'assistant',
        result: {
          status: 'needs_confirmation',
          plan: {
            action_name: 'ui_select', action_args: {}, sensitivity: 'L2', plan_id: 'p', consequences: ['Select "secret-opt" in "Size"'],
            ui: { tool: 'ui_select', page: '/', reason: '', elements: [{ target: 'e1', tag: 'select', type: '', role: '', label: 'Size', href: '' }] },
          },
        },
      },
    ])
    expect(localStorage.getItem(keyFor('bob'))).not.toContain('secret-opt')
  })
})
