import type { JSX } from 'react'

// Small inline icons (no network). Stroke inherits currentColor.
const s = (d: string) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d.split('|').map((p, i) => <path key={i} d={p} />)}
  </svg>
)

export const SparkIcon = (): JSX.Element => s('M12 3v3.5|M12 17.5V21|M3 12h3.5|M17.5 12H21|M6 6l2.4 2.4|M18 6l-2.4 2.4|M6 18l2.4-2.4|M18 18l-2.4-2.4')
export const SendIcon = (): JSX.Element => s('M22 2 11 13|M22 2l-7 20-4-9-9-4z')
