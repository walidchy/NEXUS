import { inTauri } from './api'

/** The few things only the desktop window can do. In a browser they do nothing. */
export const shell = {
  async minimise(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/window')).getCurrentWindow().minimize()
  },
  async maximise(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/window')).getCurrentWindow().toggleMaximize()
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
  /** Shows, on the screen itself, what NEXUS is about to use. */
  async ring(target: { left: number; top: number; width: number; height: number }): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/core')).invoke('show_ring', target)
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
  /** Something the shell noticed: the global shortcut, for one. */
  async on(event: 'overlay' | 'update-failed', act: () => void): Promise<() => void> {
    if (!inTauri) return () => undefined
    return (await import('@tauri-apps/api/event')).listen(event, act)
  },
  /** Told again whenever the keys are registered anew. */
  async onShortcuts(act: (taken: Taken) => void): Promise<() => void> {
    if (!inTauri) return () => undefined
    return (await import('@tauri-apps/api/event')).listen<Taken>('shortcuts', (heard) => act(heard.payload))
  },
}

export interface Taken { call: boolean; stop: boolean }
