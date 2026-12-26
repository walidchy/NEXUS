import { useSyncExternalStore } from 'react'
import { useStore } from '@/state/store'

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

/** Whether to hold still: the choice in the settings, or the one of the system. */
export function useStill(): boolean {
  const system = useSyncExternalStore(listen, () => query.matches)
  const chosen = useStore((state) => state.settings?.interface.motion ?? 'system')
  return chosen === 'system' ? system : chosen === 'reduced'
}
