import { Button, cx, RISKS } from '@/components/ui'
import { place } from '@/lib/format'
import { useSystem } from '@/lib/system'
import type { Plan, Settings, Step } from '@/lib/types'
import { answer, change, useStore } from '@/state/store'

type Level = Settings['trust']

/** How much NEXUS does without asking first. The rules themselves are in the service: `nexus.security.policy`. */
export const LEVELS: { id: Level; name: string; detail: string }[] = [
  { id: 'full', name: 'Full access', detail: 'NEXUS does what you would do yourself, at once: anywhere on this computer and in every window, chats and terminals too. A model that can see is shown the window it works in, and with a service like Claude that picture goes where your words go. It asks one time only before what cannot be taken back, such as deleting for good, sending a message, paying or signing in, and before a change that a web page may have asked for. Passwords and card numbers stay yours to type.' },
  { id: 'ask', name: 'Ask before changes', detail: 'NEXUS shows each change and waits for your yes. Looking, searching, opening something and playing music need no answer.' },
  { id: 'read', name: 'Look only', detail: 'NEXUS reads, searches and answers. It changes nothing on this computer.' },
]

/** What a level brings with it. Full access is no such thing while the hands and the eyes are off. */
export const chosen = (level: Level) => ({ trust: level, trust_chosen: true, ...(level === 'full' ? { desktop_control: true, vision: true } : {}) })

/** One choice out of three. Each says what will no longer be asked: all of them, or in a `brief` list the chosen one. */
export function Trust({ level, brief = false, onChange }: { level: Level; brief?: boolean; onChange: (level: Level) => void }) {
  return (
    <div role="radiogroup" aria-label="What NEXUS does without asking" className="grid gap-2">
      {LEVELS.map(({ id, name, detail }) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={level === id}
          onClick={() => onChange(id)}
          className={cx('press rounded-row border px-4 py-3 text-left', level === id ? 'chosen' : 'border-line-strong hover:border-faint')}
        >
          <span className="block text-body font-medium">{name}</span>
          {(!brief || level === id) && <span className="mt-1 block max-w-read text-note text-pretty text-soft">{detail}</span>}
        </button>
      ))}
    </div>
  )
}

/** Why it is asked, and what one yes for the whole task is for. */
export function Covers({ step }: { step: Step }) {
  // Right above it stands the mark of the risk, which may say the same.
  const why = step.reason === RISKS[step.risk].label ? '' : step.reason
  if (!why && !step.within) return null
  return (
    <p className="mt-1.5 text-note text-pretty text-soft">
      {why && <>{why}. </>}
      {step.within && <>One yes can be for all {step.spreads} in <span className="num text-ink" title={step.within}>{place(step.within)}</span> until this task ends.</>}
    </p>
  )
}

/**
 * The same choice, offered once to somebody who never made it: where NEXUS asks, because that is where being
 * asked every time is felt. Whatever is answered, it is not offered again. The step that waits goes ahead when
 * the answer covers it.
 */
export function TrustOffer({ plan, step, className }: { plan: Plan; step: Step; className?: string }) {
  const settings = useStore((state) => state.settings)
  if (!settings || settings.trust !== 'ask' || settings.trust_chosen) return null
  const choose = async (level: Level): Promise<void> => {
    if (!(await change(chosen(level)))) return
    if (level === 'full' && step.risk !== 'destructive') await answer(plan, step, 'once')
  }
  const [full] = LEVELS
  return (
    <div role="group" aria-label="Choose once what NEXUS does without asking" className={cx('text-note', className)}>
      <p className="text-soft">Asked every time? Choose once what NEXUS does on its own. It stays in Settings, under Permissions.</p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Button small title={full!.detail} onClick={() => void choose('full')}>{full!.name}</Button>
        <Button small tone="ghost" onClick={() => void choose('ask')}>Keep asking me</Button>
      </div>
    </div>
  )
}

/** What no choice changes. */
export function Always({ className }: { className?: string }) {
  const { name } = useSystem()
  const stop = useStore((state) => state.settings?.stop_shortcut)
  return (
    <p className={cx('text-note text-pretty text-soft', className)}>
      Whatever you choose, NEXUS never touches what {name} needs to run, never reads keys or saved passwords, never takes what it reads on a page or in a file for an order, and writes down everything it does.{stop && ` ${stop} stops it at once.`}
    </p>
  )
}
