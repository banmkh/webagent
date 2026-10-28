import type { AgentResult, ApiError } from './types'

export type Turn =
  | { role: 'user'; text: string }
  | { role: 'assistant'; result: AgentResult }
  | { role: 'assistant-streaming'; text: string }
  | { role: 'assistant-cancelled' }
  | { role: 'assistant-ui-step'; text: string }

export interface State {
  turns: Turn[]
  status: 'idle' | 'pending' | 'running_ui' | 'error'
  error?: ApiError
}

export type Action =
  | { type: 'send'; text: string }
  | { type: 'streamToken'; text: string }
  | { type: 'uiStep'; text: string }
  | { type: 'receive'; result: AgentResult }
  | { type: 'confirmSent' }
  | { type: 'error'; error: ApiError }
  | { type: 'cancel' }
  | { type: 'reset' }
  | { type: 'load'; turns: Turn[] }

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
    case 'streamToken': {
      const last = state.turns[state.turns.length - 1]
      if (last && last.role === 'assistant-streaming') {
        const streamingTurn: Turn = { role: 'assistant-streaming', text: last.text + action.text }
        return { ...state, turns: [...state.turns.slice(0, -1), streamingTurn] }
      }
      return { ...state, turns: [...state.turns, { role: 'assistant-streaming', text: action.text }] }
    }
    case 'uiStep':
      return {
        ...state,
        turns: [...state.turns, { role: 'assistant-ui-step', text: action.text }],
        status: 'running_ui',
        error: undefined,
      }
    case 'receive': {
      // result is authoritative: it replaces an in-progress streamed turn rather than appending
      // a second one — the critic loop may regenerate or abstain after tokens were streamed.
      const last = state.turns[state.turns.length - 1]
      const assistantTurn: Turn = { role: 'assistant', result: action.result }
      const turns =
        last && last.role === 'assistant-streaming'
          ? [...state.turns.slice(0, -1), assistantTurn]
          : [...state.turns, assistantTurn]
      return { ...state, turns, status: 'idle', error: undefined }
    }
    case 'confirmSent':
      return { ...state, status: 'pending', error: undefined }
    case 'error': {
      // Matches the non-streaming failure behavior (no assistant turn added): a live streamed
      // turn is dropped rather than left stranded half-typed.
      const last = state.turns[state.turns.length - 1]
      const turns = last && last.role === 'assistant-streaming' ? state.turns.slice(0, -1) : state.turns
      return { ...state, turns, status: 'error', error: action.error }
    }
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
    case 'load':
      // Replace the whole transcript with a restored one (e.g. on login, rehydrating the
      // logged-in user's saved history). Settles to idle so the persist effect can re-store it.
      return { turns: action.turns, status: 'idle', error: undefined }
    default:
      return assertNever(action)
  }
}
