import type { DomSnapshot } from './dom-snapshot'

export type { DomElement, DomSnapshot } from './dom-snapshot'

export interface HostContext {
  session_ref: string
  user_ref: string
  page_url: string
  // Short-lived host-signed user JWT, merged in per request by the API client
  // (never built into the static mount context). Absent for a guest.
  auth_token?: string
  // The user's REAL host-session token (e.g. the site's own login bearer). The
  // aud=copilot JWT above only authenticates the user TO the co-pilot; this is
  // what the co-pilot forwards on action calls so the host's own API accepts
  // them. Merged in per request alongside auth_token. Absent for a guest.
  api_token?: string
}

// A distilled prior turn sent with a request so follow-ups resolve. Assistant text is
// distilled from the turn's STRUCTURE (see history.ts) — never the raw action result body.
export interface HistoryTurn {
  role: 'user' | 'assistant'
  text: string
}

export interface Citation {
  source?: string
  title?: string
  url?: string
}

// The action's declared arg allow-list, sent by the server for the confirm-card
// edit form. Exactly the keys the server will accept — anything else is refused.
export interface EditableArgSpec {
  name: string
  required: boolean
  description?: string
}

// DOM-agent confirm-card payload: the server's FROZEN view of the element(s) a UI step will touch.
// `value` is the user's own typed value (ui_fill / ui_select only); it is never persisted.
export interface UiPlanElement {
  target: string
  tag: string
  type: string
  role: string
  label: string
  href: string
  value?: string | null
}

export interface UiPlanView {
  tool: string
  page: string
  reason: string
  elements: UiPlanElement[]
}

export interface Plan {
  action_name: string
  action_args: Record<string, unknown>
  sensitivity: string
  plan_id: string
  consequences?: string[]
  verification_required?: boolean
  editable_args?: EditableArgSpec[]
  // Set on plans produced by /v1/revise: the consumed plan this one replaced.
  revised_from?: string
  // L3 only — how the user receives their one-time code: 'host_delivered' (the site
  // sent it out-of-band, e.g. message/email), 'dev_code' (local dev stub), 'unavailable',
  // 'ui_fixed_code' (an L3 page step: the user types the fixed code 000000).
  verification_channel?: 'host_delivered' | 'dev_code' | 'unavailable' | 'ui_fixed_code'
  // Present only on DOM-agent (ui_*) plans.
  ui?: UiPlanView
}

export interface Step {
  action: string
  status_code: number
  ok: boolean
  error?: string
  result?: unknown
}

export type AgentResult =
  | { status: 'answered'; answer: string; citations?: Citation[] }
  | { status: 'needs_clarification'; question: string }
  // chain (slice B resume-after-confirm): true when the user's request has further
  // steps after this one — the host continues the chain once this plan is confirmed.
  | { status: 'needs_confirmation'; plan: Plan; chain?: boolean }
  | { status: 'needs_verification'; plan: Plan; chain?: boolean }
  | { status: 'executed'; answer?: string; result: { steps: Step[] } }
  | { status: 'refused'; refusal_code: string }
  | { status: 'blocked'; refusal_code: string }
  // DOM agent: a planned UI step for the widget to run (also returned for a confirmed ui_* plan).
  | { status: 'execute'; tool_name: string; args: Record<string, unknown>; plan_id: string; chain?: boolean }
  | { status: 'done'; answer: string }

// Widget -> server result of one executed UI step. `args` is always {}; the outcome never
// contains typed values.
export interface UiToolResult {
  plan_id: string
  tool_name: string
  args: Record<string, never>
  ok: boolean
  output: { outcome: string; url: string }
}

export interface ChatOptions {
  dom_snapshot?: DomSnapshot
  tool_results?: UiToolResult[]
  correlationId?: string
}

export interface ApiError {
  code: string
  message: string
  correlationId?: string
}

export class ApiClientError extends Error {
  code: string
  correlationId?: string

  constructor(code: string, message: string, correlationId?: string) {
    super(message)
    this.name = 'ApiClientError'
    this.code = code
    this.correlationId = correlationId
  }
}
