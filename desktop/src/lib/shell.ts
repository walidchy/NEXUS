import { inTauri } from './api'

/** The few things only the desktop window can do. In a browser they do nothing. */
export const shell = {
  async minimise(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/window')).getCurrentWindow().minimize()
  },
  async maximise(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/window')).getCurrentWindow().toggleMaximize()
  },
  /** Over everything, the bar of Windows as well, or a window again. */
  async fullScreen(full: boolean): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/window')).getCurrentWindow().setFullscreen(full)
  },
  async close(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/window')).getCurrentWindow().close()
  },
  async hide(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/window')).getCurrentWindow().hide()
  },
  async openMain(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/core')).invoke('open_main')
  },
  /** Shows, on the screen itself, what NEXUS is about to use: its pointer goes there, unless movement is unwanted. */
  async ring({ left, top, width, height }: { left: number; top: number; width: number; height: number }): Promise<void> {
    if (!inTauri) return
    const glide = document.documentElement.dataset['motion'] !== 'reduced'
    await (await import('@tauri-apps/api/core')).invoke('show_ring', { left, top, width, height, glide })
  },
  /** For the page that draws it: what is to be drawn now, and each time that changes. */
  async onAim(act: (aim: Aim) => void): Promise<() => void> {
    if (!inTauri) return () => undefined
    const stop = await (await import('@tauri-apps/api/event')).listen<Aim>('aim', ({ payload }) => act(payload))
    const now = await (await import('@tauri-apps/api/core')).invoke<Aim | null>('aim')
    if (now) act(now)
    return stop
  },
  async restartService(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/core')).invoke('restart_service')
    else location.reload()
  },
  async pickFolder(): Promise<string | null> {
    if (!inTauri) return null
    return (await import('@tauri-apps/api/core')).invoke<string | null>('pick_folder')
  },
  /** Which of the two keys that work over any application another program already owns. */
  async shortcuts(): Promise<Taken | null> {
    if (!inTauri) return null
    return (await import('@tauri-apps/api/core')).invoke<Taken>('shortcuts')
  },
  /**
   * Something the shell says: the shortcut opened the small window, NEXUS was called by voice, it went back to
   * rest. A browser has no shell. There the same word can be said on the window itself, as `nexus:called`.
   */
  async on(event: Heard, act: () => void): Promise<() => void> {
    if (!inTauri) {
      addEventListener(`nexus:${event}`, act)
      return () => removeEventListener(`nexus:${event}`, act)
    }
    return (await import('@tauri-apps/api/event')).listen(event, act)
  },
  /** Told again whenever the keys are registered anew. */
  async onShortcuts(act: (taken: Taken) => void): Promise<() => void> {
    if (!inTauri) return () => undefined
    return (await import('@tauri-apps/api/event')).listen<Taken>('shortcuts', (heard) => act(heard.payload))
  },
}

export interface Taken { call: boolean; stop: boolean }
/** The ring from the corner of its window, and the place in it that the pointer shows, in points of the screen. */
export interface Aim { width: number; height: number; x: number; y: number; glides: boolean; number: number }
/** `front`: NEXUS was called, and the large window came for it. */
type Heard = 'overlay' | 'called' | 'dismiss' | 'front' | 'update-failed'
