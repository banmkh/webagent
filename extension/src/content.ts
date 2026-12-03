// Content script (classic IIFE, injected on demand with chrome.scripting into a granted tab).
// Reuses the widget's framework-free DOM modules with the extension opt-ins (deep + redact).
// Trust: only messages from this extension's own SW/pages (sender.id === runtime.id, no
// sender.tab) carrying the current loop nonce are honoured. The registry lives only here.
import { takeSnapshot, type Registry } from '../../widget/src/dom-snapshot'
import { executeUiStep } from '../../widget/src/dom-actions'
import { challengeBoxes, detectChallenge, insideAny } from './challenge'
import type { CsRequest, CsResponse } from './protocol'
import { observeEffect, textSignature, waitForArrival, waitForQuiet } from './settle'
import { buildPageModel, contentChars } from './page-model'

const THIN_CONTENT = 250
const FILL_MAX_MS = 4000

declare global {
  interface Window {
    __webagentCS?: boolean
  }
}

export interface ContentDeps {
  doc: Document
  win: Window & typeof globalThis
  runtimeId: string
}

export function createHandler(deps: ContentDeps): (msg: CsRequest, sender: chrome.runtime.MessageSender) => Promise<CsResponse> {
  let nonce = ''
  let registry: Registry | null = null
  let origin = ''
  let baseline: { sig: string; url: string } | undefined
  // Per-load mark for our own highlight boxes (the page cannot know it).
  const overlayMark = Math.random().toString(36).slice(2) + Date.now().toString(36)

  return async (msg, sender) => {
    if (sender.id !== deps.runtimeId || sender.tab) return { ok: false, error: 'bad_sender' }
    if (msg.kind === 'init') {
      // Same loop re-attaching (service-worker restart) keeps the registry so a confirmed card can
      // still run against the snapshot it was planned on; a new loop starts clean.
      if (msg.nonce !== nonce) registry = null
      nonce = msg.nonce
      return { ok: true, kind: 'init' }
    }
    if (!nonce || msg.nonce !== nonce) return { ok: false, error: 'bad_nonce' }

    if (msg.kind === 'snapshot') {
      const read = () => {
        const challenge = detectChallenge(deps.doc)
        const snap = takeSnapshot(deps.doc, { deep: true, redact: true, menus: true, widgets: true })
        registry = snap.registry
        origin = deps.win.location.origin
        // Page Model v2: page text/facts/selection unless the user turned reading off for this site.
        const payload = buildPageModel(deps.doc, snap.payload, snap.registry, {
          query: msg.query ?? '',
          userTexts: msg.query ? [msg.query] : [],
          text: msg.pageText !== false,
          challenge: challenge !== null,
        })
        return { payload, challenge }
      }
      let page = read()
      // The result of a computation or a route search can come seconds after the page around it.
      const until = Date.now() + FILL_MAX_MS
      while (msg.fresh && msg.pageText !== false && !page.challenge && contentChars(page.payload) < THIN_CONTENT && Date.now() < until) {
        await waitForQuiet(deps.doc, { quietMs: 700, maxMs: 1500, nonce: overlayMark })
        page = read()
      }
      return { ok: true, kind: 'snapshot', ...page }
    }

    if (msg.kind === 'exec') {
      if (!registry) return { ok: false, error: 'no_snapshot' }
      const reg = registry
      // Never act inside a challenge widget, even if the server planned it.
      const boxes = challengeBoxes(deps.doc)
      const targets = msg.tool === 'ui_fill' && Array.isArray(msg.args.fields)
        ? (msg.args.fields as Array<{ target?: unknown }>).map((f) => f?.target)
        : [msg.args.target]
      for (const t of targets) {
        const el = typeof t === 'string' ? reg.get(t)?.el.deref() : undefined
        if (el && insideAny(el, boxes)) {
          return { ok: true, kind: 'exec', result: { ok: false, outcome: 'step aborted: refused_challenge', abort: 'refused_challenge' } }
        }
      }
      baseline = { sig: textSignature(deps.doc, overlayMark), url: deps.win.location.href }
      const result = await executeUiStep(msg.tool, msg.args, reg, {
        doc: deps.doc,
        win: deps.win,
        expectedOrigin: origin,
        frozen: msg.frozen ? new Map(msg.frozen) : undefined,
        settleMs: 0,
        deep: true,
        redact: true,
        rebind: true,
        widgets: true,
        allowCrossOriginTo: msg.allowCrossOriginTo,
        overlayMark,
      })
      return { ok: true, kind: 'exec', result }
    }

    if (msg.kind === 'arrive') {
      await waitForArrival(deps.doc, { nonce: overlayMark })
      return { ok: true, kind: 'arrive' }
    }

    if (msg.kind === 'settle') {
      const { effect, url } = await observeEffect(deps.doc, () => undefined, {
        quietMs: msg.quietMs,
        maxMs: msg.maxMs,
        nonce: overlayMark,
        hint: msg.hint,
        since: baseline,
      })
      baseline = undefined
      return { ok: true, kind: 'settle', effect, url }
    }
    return { ok: false, error: 'invalid' }
  }
}

// Install once per document (re-injection after a reload is a fresh document; a second
// executeScript on the same document must not add a second listener).
if (typeof window !== 'undefined' && typeof chrome !== 'undefined' && chrome.runtime?.id && !window.__webagentCS) {
  window.__webagentCS = true
  const handle = createHandler({ doc: document, win: window as Window & typeof globalThis, runtimeId: chrome.runtime.id })
  chrome.runtime.onMessage.addListener((msg: CsRequest, sender, sendResponse) => {
    handle(msg, sender).then(sendResponse, () => sendResponse({ ok: false, error: 'invalid' }))
    return true // async response
  })
}
