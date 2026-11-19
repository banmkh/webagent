// Pure validation for the options page (unit-tested without chrome.*).
import { isNonPublicHost } from './denylist'

export function isLoopbackHost(host: string): boolean {
  const h = host.replace(/^\[|\]$/g, '').toLowerCase()
  return h === 'localhost' || h === '::1' || /^127\.\d+\.\d+\.\d+$/.test(h)
}

// The backend must be https; plain http is accepted only for this computer (loopback).
export function validateBackend(raw: string): { ok: true; origin: string } | { ok: false; error: string } {
  let u: URL
  try {
    u = new URL(raw.trim())
  } catch {
    return { ok: false, error: 'Not a valid URL.' }
  }
  if (u.username || u.password) return { ok: false, error: 'The URL must not contain a username or password.' }
  if (u.protocol === 'https:') return { ok: true, origin: u.origin }
  if (u.protocol === 'http:' && isLoopbackHost(u.hostname)) return { ok: true, origin: u.origin }
  if (u.protocol === 'http:') return { ok: false, error: 'Use https (http is allowed only for localhost).' }
  return { ok: false, error: 'Only https URLs are allowed.' }
}

// Extra local origins the user lets WebAgent work on. Only private/loopback http(s) origins are
// accepted here — public sites never need it, and sensitive sites can never be unlocked.
export function parseAllowOrigins(raw: string): { ok: true; origins: string[] } | { ok: false; error: string } {
  const origins: string[] = []
  for (const line of raw.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)) {
    let u: URL
    try {
      u = new URL(line)
    } catch {
      return { ok: false, error: `Not a valid origin: ${line}` }
    }
    if ((u.protocol !== 'http:' && u.protocol !== 'https:') || !isNonPublicHost(u.hostname)) {
      return { ok: false, error: `Only local (private network or localhost) origins can be listed: ${line}` }
    }
    if (!origins.includes(u.origin)) origins.push(u.origin)
  }
  return { ok: true, origins: origins.slice(0, 20) }
}
