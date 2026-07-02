const HEX = /^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3}(?:[0-9a-fA-F]{2})?)?$/
const NAMED = /^[a-zA-Z]{3,20}$/
const FUNCTIONAL = /^(?:rgb|rgba|hsl|hsla)\(\s*[\d.%,\s]+\)$/

// Accepts only hex/named/rgb(a)/hsl(a) color tokens — never a raw string forwarded into a
// stylesheet. Anything else (including attempts to break out of a style/attribute context) is
// rejected; callers fall back to a safe default.
export function safeColor(value: string): string | null {
  const trimmed = value.trim()
  if (HEX.test(trimmed) || NAMED.test(trimmed) || FUNCTIONAL.test(trimmed)) {
    return trimmed
  }
  return null
}
