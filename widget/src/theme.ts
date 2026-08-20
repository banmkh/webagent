// Widget theme selection, persisted in a cookie so a user's choice survives reloads and
// follows them across the site (default: slate). The value is a tiny enum string, so the
// 4 KB cookie cap is a non-issue (unlike the chat transcript, which uses Web Storage).

export type ThemeId = 'slate' | 'aurora' | 'arcade'

export interface ThemeMeta {
  id: ThemeId
  label: string
  swatch: string // representative accent, for the picker dot
}

export const THEMES: ThemeMeta[] = [
  { id: 'slate', label: 'Slate', swatch: '#8a5a2b' },
  { id: 'aurora', label: 'Aurora', swatch: '#0e7490' },
  { id: 'arcade', label: 'Arcade', swatch: '#22d3ee' },
]

export const DEFAULT_THEME: ThemeId = 'slate'

const COOKIE = 'copilot_theme'
const ONE_YEAR = 60 * 60 * 24 * 365

function isTheme(v: string): v is ThemeId {
  return v === 'slate' || v === 'aurora' || v === 'arcade'
}

export function loadTheme(): ThemeId {
  try {
    const match = document.cookie.match(/(?:^|;\s*)copilot_theme=([^;]+)/)
    if (match) {
      const val = decodeURIComponent(match[1])
      if (isTheme(val)) return val
    }
  } catch {
    // document.cookie can throw in sandboxed frames — fall back to the default.
  }
  return DEFAULT_THEME
}

export function saveTheme(theme: ThemeId): void {
  try {
    document.cookie = `${COOKIE}=${theme}; path=/; max-age=${ONE_YEAR}; SameSite=Lax`
  } catch {
    // Persisting is best-effort; the in-memory choice still applies this session.
  }
}
