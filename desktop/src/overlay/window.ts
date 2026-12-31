import { inTauri } from '@/lib/api'

/** The small window itself. In a browser there is none, and nothing happens. */
export const small = {
  /** This page listens now. It is told the word that it has missed: it began before anybody needed it, or only just. */
  async begun(): Promise<string | null> {
    return inTauri ? (await import('@tauri-apps/api/core')).invoke<string | null>('begun') : null
  },
  /** Takes it from the screen, and lets this page rest until it is called again. Only hidden, it would go on drawing. */
  async leave(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/core')).invoke('leave')
  },
  /** So much of it is used, from its lower edge up. The empty rest of it lets every click through to the program below. */
  async fit(height: number): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/core')).invoke('fit', { height })
  },
}
