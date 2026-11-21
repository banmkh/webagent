// PII masking for page text (Page Model v2, plan §3.4). Applied to main_text, facts, region labels
// and the selection before anything leaves the page: everything maskSecretLike masks (cards,
// IBANs, JWTs, long tokens, key=secret) plus emails, phone numbers and SSN-like ids. Prices are
// never masked. A value the user typed into the chat themselves is exempt (they already shared it).
// Residual (documented): free-text names and street addresses are NOT masked.
import { maskSecretLike } from '../../widget/src/dom-snapshot'

const EMAIL = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g
const SSN = /\b\d{3}-\d{2}-\d{4}\b/g
// Phone-like: optional +, digits with spaces/dashes/dots/parentheses; 9-15 digits in total.
const PHONE = /(?<![\w.,])\+?\(?\d[\d \-.()]{7,}\d(?![\w])/g
const CURRENCY = /[$€£¥₫]|\b(?:VND|USD|EUR|GBP|vnđ|vnd|đồng)\b|\dđ/i

function moneyNear(whole: string, start: number, end: number): boolean {
  return CURRENCY.test(whole.slice(Math.max(0, start - 4), start)) || CURRENCY.test(whole.slice(end - 1, end + 5))
}

function grouped(m: string): boolean {
  // 1,234,567.00 / 250.000 (thousand groups of exactly 3) — an amount, not a phone shape
  return /^\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$/.test(m.trim())
}

// Values the user typed that would otherwise be masked: kept verbatim in page text.
function typedValues(userTexts: string[]): string[] {
  const out = new Set<string>()
  for (const t of userTexts) {
    for (const re of [EMAIL, SSN, PHONE]) for (const m of t.matchAll(re)) out.add(m[0].trim())
    for (const w of t.split(/\s+/)) if (w.length >= 6) out.add(w)
  }
  return [...out].filter((v) => v.length >= 4).sort((a, b) => b.length - a.length)
}

export function maskPii(text: string, userTexts: string[] = []): string {
  if (!text) return text
  // Shield user-typed values behind placeholders so no rule below can touch them.
  const kept: string[] = []
  let t = text
  for (const v of typedValues(userTexts)) {
    if (t.includes(v)) {
      t = t.split(v).join(`\u0000${kept.length}\u0000`)
      kept.push(v)
    }
  }
  t = t.replace(EMAIL, '[email]')
  t = t.replace(SSN, '[id]')
  t = maskSecretLike(t) // cards (Luhn), IBAN, JWT, long tokens, key=secret — before phones
  t = t.replace(PHONE, (m: string, offset: number, whole: string) => {
    const digits = m.replace(/\D/g, '')
    if (digits.length < 9 || digits.length > 15) return m
    if (grouped(m) || moneyNear(whole, offset, offset + m.length)) return m
    const lead = m.match(/^\s*/)?.[0] ?? ''
    const tail = m.match(/\s*$/)?.[0] ?? ''
    return `${lead}[phone]${tail}`
  })
  return t.replace(/\u0000(\d+)\u0000/g, (_, i: string) => kept[Number(i)])
}
