import type { HostContext } from './types'

const SESSION_REF_KEY = '__copilot_session_ref__'

function generateAnonId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `anon-${Math.random().toString(36).slice(2)}-${Date.now()}`
}

// localStorage can throw in private-browsing modes (e.g. Safari) even when it exists on
// window, so every access is guarded; a thrown read/write just falls back to a fresh,
// unpersisted id for that page load.
export function getOrCreateAnonId(): string {
  try {
    const existing = localStorage.getItem(SESSION_REF_KEY)
    if (existing) return existing
    const id = generateAnonId()
    localStorage.setItem(SESSION_REF_KEY, id)
    return id
  } catch {
    return generateAnonId()
  }
}

export interface BuildHostContextOptions {
  userRef?: string
}

export function buildHostContext(options: BuildHostContextOptions = {}): HostContext {
  const sessionRef = getOrCreateAnonId()
  return {
    page_url: location.href,
    session_ref: sessionRef,
    user_ref: options.userRef || sessionRef,
  }
}
