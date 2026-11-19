// Client mirror of the server's origin policy (copilot.ui_origin): built-in sensitive hosts and
// non-public hosts are refused BEFORE anything is uploaded. Parity-tested against
// tests/fixtures/sensitive_host_rules.json (the server's own list).
import rules from '../../tests/fixtures/sensitive_host_rules.json'

interface Rule {
  domains?: string[]
  label_contains?: string[]
  label_equals?: string[]
  first_label?: string[]
}
const RULES = rules as Record<string, Rule>

export function normalizeHost(host: string): string {
  let h = host.trim().toLowerCase().replace(/\.$/, '')
  try {
    h = new URL(`http://${h}`).hostname // IDNA → punycode, strips brackets/port handling below
  } catch {
    /* keep */
  }
  return h.replace(/^\[|\]$/g, '')
}

export function sensitiveCategory(rawHost: string): string | null {
  const host = normalizeHost(rawHost)
  const labels = host.split('.').filter(Boolean)
  if (!labels.length) return null
  for (const [category, rule] of Object.entries(RULES)) {
    if ((rule.domains ?? []).some((d) => host === d || host.endsWith('.' + d))) return category
    if ((rule.label_contains ?? []).some((t) => labels.some((l) => l.includes(t)))) return category
    if (labels.some((l) => (rule.label_equals ?? []).includes(l))) return category
    if ((rule.first_label ?? []).includes(labels[0]) && labels.length > 2) return category
  }
  return null
}

const IPV4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/

export function isNonPublicHost(rawHost: string): boolean {
  const host = normalizeHost(rawHost)
  const m = IPV4.exec(host)
  if (m) {
    const [a, b] = [Number(m[1]), Number(m[2])]
    return a === 10 || a === 127 || a === 0 || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) ||
      (a === 192 && b === 168) || (a === 100 && b >= 64 && b <= 127)
  }
  if (host.includes(':')) return host === '::1' || /^f[cd]/.test(host) || host.startsWith('fe80')
  return !host.includes('.') || host === 'localhost' || /\.(local|internal|lan|localhost)$/.test(host)
}

// Allowed iff http(s), not sensitive, and (public or explicitly allowlisted). `allow` = origins.
export function isDeniedOrigin(origin: string, allow: string[] = []): boolean {
  let u: URL
  try {
    u = new URL(origin)
  } catch {
    return true
  }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return true
  if (u.username || u.password) return true
  if (sensitiveCategory(u.hostname)) return true
  if (isNonPublicHost(u.hostname) && !allow.includes(u.origin)) return true
  return false
}
