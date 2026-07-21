// Widget size preference (the chat window's scale), persisted in a cookie like the theme —
// a tiny enum, so the 4 KB cookie cap is a non-issue (unlike the chat transcript, which uses
// Web Storage). The chosen size drives a single `--cp-scale` factor (see styles.ts) that grows
// the panel AND its font together: the font size follows the window size, one lever.

export type SizeId = 'sm' | 'md' | 'lg'

export interface SizeMeta {
  id: SizeId
  label: string
}

export const SIZES: SizeMeta[] = [
  { id: 'sm', label: 'Small' },
  { id: 'md', label: 'Medium' },
  { id: 'lg', label: 'Large' },
]

export const DEFAULT_SIZE: SizeId = 'md'

const COOKIE = 'copilot_size'
const ONE_YEAR = 60 * 60 * 24 * 365

function isSize(v: string): v is SizeId {
  return v === 'sm' || v === 'md' || v === 'lg'
}

export function loadSize(): SizeId {
  try {
    const match = document.cookie.match(/(?:^|;\s*)copilot_size=([^;]+)/)
    if (match) {
      const val = decodeURIComponent(match[1])
      if (isSize(val)) return val
    }
  } catch {
    // document.cookie can throw in sandboxed frames — fall back to the default.
  }
  return DEFAULT_SIZE
}

export function saveSize(size: SizeId): void {
  try {
    document.cookie = `${COOKIE}=${size}; path=/; max-age=${ONE_YEAR}; SameSite=Lax`
  } catch {
    // Persisting is best-effort; the in-memory choice still applies this session.
  }
}
