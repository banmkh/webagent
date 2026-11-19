// Content script (classic IIFE, injected on demand with chrome.scripting into a granted tab).
// Reuses the widget's framework-free DOM modules with the extension opt-ins (deep + redact).
// Trust: only messages from this extension's own SW/pages (sender.id === runtime.id, no
// sender.tab) carrying the current loop nonce are honoured. The registry lives only here.
import { takeSnapshot, type Registry } from '../../widget/src/dom-snapshot'
import { executeUiStep } from '../../widget/src/dom-actions'
import { challengeBoxes, detectChallenge, insideAny } from './challenge'
import type { CsRequest, CsResponse } from './protocol'
import { observeEffect } from './settle'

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
  // Per-load mark for our own highlight boxes (the page cannot know it).
  const overlayMark = Math.random().toString(36).slice(2) + Date.now().toString(36)

  return async (msg, sender) => {
    if (sender.id !== deps.runtimeId || sender.tab) return { ok: false, error: 'bad_sender' }
    if (msg.kind === 'init') {
      nonce = msg.nonce
      registry = null
      return { ok: true, kind: 'init' }
    }
    if (!nonce || msg.nonce !== nonce) return { ok: false, error: 'bad_nonce' }

    if (msg.kind === 'snapshot') {
      const challenge = detectChallenge(deps.doc)
      const snap = takeSnapshot(deps.doc, { deep: true, redact: true })
      registry = snap.registry
      origin = deps.win.location.origin
      return { ok: true, kind: 'snapshot', payload: snap.payload, challenge }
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
      const result = await executeUiStep(msg.tool, msg.args, reg, {
        doc: deps.doc,
        win: deps.win,
        expectedOrigin: origin,
        frozen: msg.frozen ? new Map(msg.frozen) : undefined,
        settleMs: 0,
        deep: true,
        redact: true,
        allowCrossOriginTo: msg.allowCrossOriginTo,
        overlayMark,
      })
      return { ok: true, kind: 'exec', result }
    }

    if (msg.kind === 'settle') {
      const { effect, url } = await observeEffect(deps.doc, () => undefined, {
        quietMs: msg.quietMs,
        maxMs: msg.maxMs,
        nonce: overlayMark,
        hint: msg.hint,
      })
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
