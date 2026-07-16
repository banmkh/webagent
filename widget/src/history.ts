import type { Turn } from './reducer'
import type { AgentResult, HistoryTurn } from './types'

// Distills the widget transcript into the compact, redacted prior-turn list sent with a request
// so the server can resolve follow-ups ("its price", "buy that one").
//
// REDACTION IS LOAD-BEARING: an assistant turn's text is derived from the turn's STRUCTURE, never
// from `step.result` — that field is the raw host-API response body, which may carry PII. We send
// only the answer prose or a terse "[proposed/completed action: <name>]" marker. The server
// re-sanitizes everything on receipt; this client-side pass is defense in depth.

// eslint-disable-next-line no-control-regex
const CONTROL_CHARS = /[\x00-\x1f\x7f]/g

function clamp(text: string, maxChars: number): string {
  return text.replace(CONTROL_CHARS, '').trim().slice(0, maxChars)
}

// Structure → short text. Reads action NAMES only, never result bodies.
export function distillResult(result: AgentResult): string | null {
  switch (result.status) {
    case 'answered':
      return result.answer
    case 'needs_confirmation':
    case 'needs_verification':
      return `[proposed action: ${result.plan.action_name}]`
    case 'executed':
      return `[completed action: ${result.result.steps.map((s) => s.action).join(', ')}]`
    // refused / blocked / needs_clarification carry no durable referent — omit.
    default:
      return null
  }
}

export function distillHistory(turns: Turn[], maxTurns: number, maxChars: number): HistoryTurn[] {
  if (maxTurns <= 0) return []
  const out: HistoryTurn[] = []
  for (const turn of turns) {
    // Direct role checks so TS narrows the union; streaming/cancelled turns fall through (skipped).
    if (turn.role === 'user') {
      const text = clamp(turn.text, maxChars)
      if (text) out.push({ role: 'user', text })
    } else if (turn.role === 'assistant') {
      const distilled = distillResult(turn.result)
      if (distilled == null) continue
      const text = clamp(distilled, maxChars)
      if (text) out.push({ role: 'assistant', text })
    }
  }
  return out.slice(-maxTurns)
}
