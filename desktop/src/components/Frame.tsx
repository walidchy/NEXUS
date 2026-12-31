import { AnimatePresence, motion } from 'motion/react'
import {
  Bell, Command, Copy, FolderGit2, History, Maximize2, MessagesSquare, Minus, PanelLeftClose, PanelLeftOpen, Settings2, Smartphone, X,
} from 'lucide-react'
import { useState } from 'react'
import { api, inTauri } from '@/lib/api'
import { when } from '@/lib/format'
import { MOVE, QUICK } from '@/lib/motion'
import { shell } from '@/lib/shell'
import { useSystem } from '@/lib/system'
import type { Mind } from '@/lib/types'
import { attempt, dismiss, enterImmersive, open, type Screen, showBar, useStore } from '@/state/store'
import { Glyph } from './Glyph'
import { cx, IconButton } from './ui'
import { MicBadge } from './Voice'

const PLACES: { screen: Screen; label: string; icon: typeof Command }[] = [
  { screen: 'center', label: 'Center', icon: Command },
  { screen: 'conversation', label: 'Conversation', icon: MessagesSquare },
  { screen: 'projects', label: 'Projects', icon: FolderGit2 },
  { screen: 'timeline', label: 'History', icon: History },
  { screen: 'settings', label: 'Settings', icon: Settings2 },
]

/** The screens that are reached from another one, which stays marked while they are open. */
const INSIDE: Partial<Record<Screen, Screen>> = { machine: 'center' }

/** The places, as signs at the side. Their names come out beside them for whoever points at them or goes there by keyboard. */
export function Rail() {
  const shown = useStore((state) => state.screen)
  const screen = INSIDE[shown] ?? shown
  return (
    <nav aria-label="Screens" className="relative z-30 flex w-rail shrink-0 flex-col gap-1.5 px-2.5 pt-1.5 pb-4">
      {PLACES.map(({ screen: place, label, icon: Icon }) => {
        const here = place === screen
        return (
          <button
            key={place}
            type="button"
            aria-current={here ? 'page' : undefined}
            onClick={() => open(place)}
            className={cx('group/place press relative grid size-11 shrink-0 place-items-center rounded-row last:mt-auto', here ? 'text-ink' : 'text-faint hover:text-ink')}
          >
            {here && <motion.span layoutId="here" className="absolute inset-0 rounded-row bg-raised" transition={MOVE} />}
            <Icon size={20} strokeWidth={1.6} className={cx('relative', here && 'text-accent')} aria-hidden />
            <span className="pointer-events-none absolute left-full ml-2 origin-left scale-95 rounded-control border border-line-strong bg-slab px-2.5 py-1 text-note whitespace-nowrap text-ink opacity-0 shadow-float transition-[opacity,scale] group-focus-visible/place:scale-100 group-focus-visible/place:opacity-100 group-hover/place:scale-100 group-hover/place:opacity-100">{label}</span>
          </button>
        )
      })}
    </nav>
  )
}

function Notices() {
  const [shown, setShown] = useState(false)
  const notices = useStore((state) => state.notices)
  const unread = notices.filter((notice) => !notice.read_at).length
  const toggle = (): void => {
    if (shown && unread) {
      void attempt(api.post('/notifications/read'))
      useStore.setState({ notices: notices.map((notice) => ({ ...notice, read_at: notice.read_at ?? new Date().toISOString() })) })
    }
    setShown(!shown)
  }
  const remove = (id: string): void => {
    void attempt(api.remove(`/notifications/${id}`))
    useStore.setState({ notices: notices.filter((notice) => notice.id !== id) })
  }
  return (
    <div className="relative" data-tauri-drag-region="false">
      <IconButton icon={Bell} size={16} label={unread ? `${unread} new notifications` : 'Notifications'} aria-expanded={shown} onClick={toggle} />
      {unread > 0 && <span className="pointer-events-none absolute top-1.5 right-1.5 size-2 rounded-full border border-void bg-amber" aria-hidden />}
      <AnimatePresence>
        {shown && (
          <motion.div initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.97 }} transition={QUICK} className="absolute top-10 right-0 z-50 max-h-[70vh] w-88 origin-top-right overflow-auto rounded-card border border-line-strong bg-slab p-1.5 shadow-float">
            {notices.length === 0 && <p className="px-3.5 py-6 text-note text-soft">Nothing to tell you. Reminders, alerts and what an automation did are listed here.</p>}
            {notices.map((notice) => (
              <div key={notice.id} className="group flex gap-2 rounded-row px-3 py-2.5 hover:bg-raised">
                <span className={cx('mt-1.5 size-1.5 shrink-0 rounded-full', notice.read_at ? 'bg-line-strong' : notice.kind === 'alert' ? 'bg-amber' : 'bg-cyan')} aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="selectable text-body whitespace-pre-line">{notice.title}</p>
                  {notice.body && <p className="selectable mt-0.5 text-note whitespace-pre-line text-soft">{notice.body}</p>}
                  <p className="mt-0.5 text-meta text-faint">{when(notice.created_at)}</p>
                </div>
                <IconButton icon={X} size={13} label="Remove" className="size-6 opacity-0 group-hover:opacity-100 focus-visible:opacity-100" onClick={() => remove(notice.id)} />
              </div>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

/** Who answers at this moment, and where that is. */
function thinks(mind: Mind | null): string {
  if (!mind || mind.provider === 'none') return 'No model, all local'
  if (mind.resting) return mind.spare ? `${mind.spare}, in place of ${mind.label}` : `${mind.label} does not answer`
  return `${mind.label}${mind.private ? ', on this computer' : ', in the cloud'}`
}

/** The bar on top. With the side bar closed nothing of it is seen until somebody points at it or comes there by keyboard,
 * except what the user has to know: that the screen is being looked at, and that a phone is watching. */
export function TitleBar() {
  const { machine, mind, watching, settings, phone, bar, link, firstRun, screen } = useStore((state) => state)
  const phones = phone?.phones.filter((row) => row.connected) ?? []
  const bare = !bar && link === 'live' && !firstRun
  const quiet = cx('flex items-center gap-1', bare && 'opacity-0 transition-opacity group-focus-within/top:opacity-100 group-hover/top:opacity-100 [@media(hover:none)]:opacity-100')
  const { mac, key, fullScreen } = useSystem()
  return (
    // On a Mac the three buttons of the system stand at the left, and the bar leaves them their room.
    <header data-tauri-drag-region className={cx('group/top relative z-40 flex h-11 shrink-0 items-center justify-between gap-4 pr-1.5', mac && inTauri ? 'pl-21' : 'pl-3')}>
      <div className={cx(quiet, 'min-w-0')}>
        {link === 'live' && !firstRun && (
          <IconButton icon={bar ? PanelLeftClose : PanelLeftOpen} label={`${bar ? 'Close' : 'Open'} the side bar (${key('B')})`} aria-expanded={bar} onClick={() => showBar(!bar)} />
        )}
        {!bare && (
          <div className="pointer-events-none ml-1 flex min-w-0 items-center gap-2.5">
            <span className="shrink-0"><Glyph size={20} /></span>
            <span className="wide text-note font-semibold tracking-wide">NEXUS</span>
            {machine && <span className="ml-2 max-w-56 truncate text-meta text-faint max-sm:hidden">{machine.host}</span>}
          </div>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-1 whitespace-nowrap">
        {watching && <span className="mr-2 flex items-center gap-2 text-note text-amber"><span className="size-2 rounded-full bg-amber" aria-hidden />Looking at the screen</span>}
        {phones.length > 0 && (
          <button type="button" onClick={() => open('settings', 'phone')} className="mr-1 flex h-7 items-center gap-1.5 rounded-control px-2 text-note text-cyan hover:bg-raised" title="A paired phone sees what NEXUS is doing">
            <Smartphone size={14} aria-hidden />{phones.length === 1 ? `${phones[0]?.name} is watching` : `${phones.length} phones are watching`}
          </button>
        )}
        <div className={quiet}>
          {settings?.desktop_control && <span className="mr-2 text-note text-soft max-sm:hidden">Desktop control is on</span>}
          <button type="button" onClick={() => open('settings', 'model')} className="mr-1 flex h-7 items-center gap-2 rounded-control px-2 text-note text-soft hover:bg-raised hover:text-ink">
            <span className={cx('size-1.5 rounded-full', mind?.resting ? 'bg-amber' : mind?.ready ? 'bg-cyan' : 'bg-line-strong')} aria-hidden />
            {thinks(mind)}
          </button>
          <MicBadge />
          <Notices />
          {screen === 'center' && link === 'live' && !firstRun && <IconButton icon={Maximize2} size={15} label={`Full screen (${fullScreen})`} onClick={() => enterImmersive(true)} />}
          {inTauri && !mac && (
            <>
              <IconButton icon={Minus} size={16} label="Minimise" onClick={() => void shell.minimise()} />
              <IconButton icon={Copy} size={14} label="Resize" onClick={() => void shell.maximise()} />
              <IconButton icon={X} size={16} label="Close to the tray" onClick={() => void shell.close()} className="hover:bg-red hover:text-void" />
            </>
          )}
        </div>
      </div>
    </header>
  )
}

export function Toasts() {
  const toasts = useStore((state) => state.toasts)
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-6 z-50 flex flex-col items-center gap-2" aria-live="polite">
      <AnimatePresence>
        {toasts.map((toast) => (
          <motion.div
            key={toast.id}
            layout
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97 }}
            transition={MOVE}
            className={cx('pointer-events-auto flex max-w-[min(92vw,560px)] items-center gap-3 rounded-row border bg-slab py-2 pr-2 pl-4 text-body shadow-float', toast.tone === 'bad' ? 'border-red/45' : 'border-line-strong')}
          >
            <span>{toast.text}</span>
            {toast.undo && <button type="button" className="font-medium text-accent" onClick={() => { toast.undo?.(); dismiss(toast.id) }}>Undo</button>}
            <IconButton icon={X} size={14} label="Dismiss" className="size-7" onClick={() => dismiss(toast.id)} />
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}
