import { useSyncExternalStore } from 'react'
import { useStore } from '@/state/store'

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
