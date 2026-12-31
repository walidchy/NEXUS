import { useStore } from '@/state/store'

/** What differs from one system to the other in words and keys. */
export interface System {
  mac: boolean
  name: string
  /** NEXUS can press buttons and type in other programs here. */
  hands: boolean
  /** A key together with the one every order begins with. */
  key: (letter: string) => string
  fullScreen: string
  start: { label: string; detail: string }
  /** What the field for a key over any application asks for. */
  shortcut: string
  /** What is asked the first time a phone may come in. */
  firewall: string
}

const WINDOWS: System = {
  mac: false,
  name: 'Windows',
  hands: true,
  key: (letter) => `Ctrl ${letter}`,
  fullScreen: 'F11',
  start: { label: 'Start with Windows', detail: 'NEXUS starts in the tray, without a window, and waits to be called.' },
  shortcut: 'A key with Ctrl, Alt or Shift, such as Ctrl+Alt+Space.',
  firewall: 'The first time, Windows asks whether NEXUS may be reached from your network. Say yes for private networks: without it a phone finds nothing.',
}

const MAC: System = {
  mac: true,
  name: 'macOS',
  hands: true,
  key: (letter) => `⌘${letter}`,
  fullScreen: 'F',
  start: { label: 'Open at login', detail: 'NEXUS starts in the menu bar, without a window, and waits to be called.' },
  shortcut: 'A key with Control, Option, Command or Shift, such as Option+Shift+Space.',
  firewall: 'With the firewall of your Mac on, macOS asks once whether NEXUS may accept connections. Say Allow: without it a phone finds nothing.',
}

/** Anything else is run from a checkout, by somebody who knows what works there. */
const OTHER: System = { ...WINDOWS, name: 'the system', hands: false, start: { ...WINDOWS.start, label: 'Start with the computer' } }

/** Which one it is, by the name the service gives it, or as the page itself is told before the service has answered. */
export function system(name: string): System {
  if (/^mac|macintosh/i.test(name)) return MAC
  return /linux/i.test(name) ? OTHER : WINDOWS
}

export const useSystem = (): System => system(useStore((state) => state.machine?.system) ?? navigator.userAgent)
