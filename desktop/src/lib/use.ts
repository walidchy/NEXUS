import { useCallback, useEffect, useState } from 'react'
import { explain } from '@/state/store'

export type Loaded<T> = { state: 'loading' } | { state: 'failed'; message: string } | { state: 'ready'; data: T }

/**
 * Reads something and keeps the last good answer while it reads again, so a screen does not blink.
 * `key` names what is read. A change of `version` reads it again.
 */
export function useLoad<T>(read: () => Promise<T>, key: string, version: unknown = 0): [Loaded<T>, () => void] {
  const [found, setFound] = useState<{ key: string; loaded: Loaded<T> }>({ key, loaded: { state: 'loading' } })
  const [again, setAgain] = useState(0)
  useEffect(() => {
    let current = true
    read().then(
      (data) => current && setFound({ key, loaded: { state: 'ready', data } }),
      (error: unknown) =>
        current &&
        setFound((before) =>
          before.key === key && before.loaded.state === 'ready' ? before : { key, loaded: { state: 'failed', message: explain(error) } },
        ),
    )
    return () => {
      current = false
    }
    // `read` is new on every render. The key says when it reads something else.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, version, again])
  const reload = useCallback(() => setAgain((count) => count + 1), [])
  return [found.key === key ? found.loaded : { state: 'loading' }, reload]
}
