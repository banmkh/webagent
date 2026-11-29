// Scripted Driver for loop tests: queues of page snapshots and server replies, call counters.
import type { DomElement, DomSnapshot } from '../../../widget/src/dom-snapshot'
import type { AgentResult, ChatBody } from '../api'
import type { Driver, LoopState, Step } from '../loop'
import type { ChallengeInfo, Effect, StopReason } from '../protocol'

export const ORIGIN = 'https://shop.example'

export function el(ref: string, label: string, extra: Partial<DomElement> = {}): DomElement {
  return {
    ref, tag: 'button', type: 'button', role: '', label, name: '', dom_key: '', placeholder: '', autocomplete: '',
    href: '', target_blank: false, in_form: false, form_method: '', form_action: '', data_hint: '', sensitive: false,
    disabled: false, has_value: false, options: [], ...extra,
  }
}

export function snap(path = '/', elements: DomElement[] = [el('e1', 'Add to cart')], origin = ORIGIN): DomSnapshot {
  return { origin, url: origin + path, title: 'Shop', truncated: false, elements }
}

export const execute = (tool: string, args: Record<string, unknown>, planId = 'p'): AgentResult =>
  ({ status: 'execute', tool_name: tool, args, plan_id: planId })
export const done = (answer = 'Done.'): AgentResult => ({ status: 'done', answer })

export type ExecReply = { ok: boolean; outcome: string; abort?: string } | { navigated: string }
export type SettleReply = { effect: Effect; url: string } | { navigated: string }

export interface Script {
  precheck?: { denied: boolean; granted: boolean }
  snapshots?: Array<{ payload: DomSnapshot; challenge: ChallengeInfo | null }>
  replies?: AgentResult[]
  confirmReplies?: AgentResult[]
  exec?: ExecReply[]
  settle?: SettleReply[]
  loads?: Array<{ origin: string; url: string } | null>
  failPersistAt?: number
  awaitLoad?: () => Promise<{ origin: string; url: string } | null>
}

export class FakeDriver implements Driver {
  calls = { precheck: 0, snapshot: 0, chat: 0, confirm: 0, exec: 0, settle: 0, awaitLoad: 0, persist: 0 }
  bodies: ChatBody[] = []
  cids: string[] = []
  execs: Step[] = []
  persisted: LoopState[] = []
  emitted: LoopState[] = []
  constructor(public s: Script) {}

  private take<T>(q: T[] | undefined, what: string): T {
    const v = q?.shift()
    if (v === undefined) throw new Error(`script exhausted: ${what}`)
    return v
  }
  async precheck() {
    this.calls.precheck++
    return this.s.precheck ?? { denied: false, granted: true }
  }
  queries: string[] = []
  async snapshot(query = '') {
    this.calls.snapshot++
    this.queries.push(query)
    if (!this.s.snapshots?.length) return { payload: snap(), challenge: null }
    return this.take(this.s.snapshots, 'snapshot')
  }
  async exec(step: Step) {
    this.calls.exec++
    this.execs.push(structuredClone(step))
    return this.s.exec?.length ? this.take(this.s.exec, 'exec') : { ok: true, outcome: `${step.tool} done` }
  }
  async settle() {
    this.calls.settle++
    return this.s.settle?.length ? this.take(this.s.settle, 'settle') : { effect: 'dom' as Effect, url: ORIGIN + '/' }
  }
  async awaitLoad() {
    this.calls.awaitLoad++
    if (this.s.awaitLoad) return this.s.awaitLoad()
    return this.s.loads?.length ? this.take(this.s.loads, 'load') : { origin: ORIGIN, url: ORIGIN + '/next' }
  }
  async chat(body: ChatBody, cid: string) {
    this.calls.chat++
    this.bodies.push(structuredClone(body))
    this.cids.push(cid)
    return this.take(this.s.replies, 'chat reply')
  }
  codes: Array<string | undefined> = []
  async confirm(_planId: string, cid: string, code?: string) {
    this.calls.confirm++
    this.cids.push(cid)
    this.codes.push(code)
    return this.take(this.s.confirmReplies, 'confirm reply')
  }
  async persist(s: LoopState) {
    this.calls.persist++
    if (this.s.failPersistAt !== undefined && this.calls.persist >= this.s.failPersistAt) throw new Error('QUOTA_BYTES')
    this.persisted.push(structuredClone(s))
  }
  emit(s: LoopState) {
    this.emitted.push(s)
  }
  errorReason(): StopReason {
    return 'network'
  }
}

export const START = (message = 'add the shirt to my cart') => ({
  type: 'start' as const, message, history: [], tabId: 7, origin: ORIGIN, loopId: 'L1', nonce: 'N1',
})
