import { useEffect, useState } from 'react'

/**
 * Goes up every so many milliseconds while somebody can see this page, and at once when it is seen again. What a
 * screen reads anew on each beat is not read for a window that is hidden or minimised.
 */
export function useBeat(every: number): number {
  const [beat, setBeat] = useState(0)
  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined
    const next = (): void => setBeat((count) => count + 1)
    const follow = (): void => {
      clearInterval(timer)
      if (document.visibilityState === 'visible') timer = setInterval(next, every)
    }
    const change = (): void => {
      follow()
      if (document.visibilityState === 'visible') next()
    }
    follow()
    document.addEventListener('visibilitychange', change)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', change)
    }
  }, [every])
  return beat
}
