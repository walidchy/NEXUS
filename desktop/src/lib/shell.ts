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
  async restartService(): Promise<void> {
    if (inTauri) await (await import('@tauri-apps/api/core')).invoke('restart_service')
    else location.reload()
  },
  async pickFolder(): Promise<string | null> {
    if (!inTauri) return null
    return (await import('@tauri-apps/api/core')).invoke<string | null>('pick_folder')
  },
  /** Something the shell noticed: the global shortcut, for one. */
  async on(event: 'listen' | 'overlay', act: () => void): Promise<() => void> {
    if (!inTauri) return () => undefined
    return (await import('@tauri-apps/api/event')).listen(event, act)
  },
}
