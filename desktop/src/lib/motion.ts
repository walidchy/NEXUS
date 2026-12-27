import { useSyncExternalStore } from 'react'

/** The curve everything settles on. `styles/app.css` names the same values for what CSS moves. */
export const SETTLE = [0.2, 0.8, 0.2, 1] as const
/** A control answers. */
export const QUICK = { duration: 0.16, ease: SETTLE } as const
/** A panel arrives, or leaves a little faster. */
export const MOVE = { duration: 0.32, ease: SETTLE } as const

const query = matchMedia('(prefers-reduced-motion: reduce)')
const listen = (tell: () => void): (() => void) => {
  query.addEventListener('change', tell)
  return () => query.removeEventListener('change', tell)
}

/** Whether to hold still: what the user chose for every program, in the settings of the system. */
export function useStill(): boolean {
  return useSyncExternalStore(listen, () => query.matches)
}
