import type { AgentResult, ApiError } from './types'

export type Turn =
  | { role: 'user'; text: string }
  | { role: 'assistant'; result: AgentResult }
  | { role: 'assistant-cancelled' }

export interface State {
  turns: Turn[]
  status: 'idle' | 'pending' | 'error'
  error?: ApiError
}

export type Action =
  | { type: 'send'; text: string }
  | { type: 'receive'; result: AgentResult }
  | { type: 'confirmSent' }
  | { type: 'error'; error: ApiError }
  | { type: 'cancel' }
  | { type: 'reset' }

export const initialState: State = { turns: [], status: 'idle' }

function assertNever(action: never): never {
  throw new Error(`Unhandled action: ${JSON.stringify(action)}`)
}

export function reducer(state: State, action: Action): State {
  switch (action.type) {
    case 'send':
      return {
        ...state,
        turns: [...state.turns, { role: 'user', text: action.text }],
        status: 'pending',
        error: undefined,
      }
    case 'receive':
      return {
        ...state,
        turns: [...state.turns, { role: 'assistant', result: action.result }],
        status: 'idle',
        error: undefined,
      }
    case 'confirmSent':
      return { ...state, status: 'pending', error: undefined }
    case 'error':
      return { ...state, status: 'error', error: action.error }
    case 'cancel':
      // Resolves the live L2/L3 prompt without wiping prior conversation history.
      return {
        ...state,
        turns: [...state.turns, { role: 'assistant-cancelled' }],
        status: 'idle',
        error: undefined,
      }
    case 'reset':
      return initialState
    default:
      return assertNever(action)
  }
}
