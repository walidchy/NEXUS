import { Button, cx } from '@/components/ui'
import type { Plan, Settings, Step } from '@/lib/types'
import { answer, change, useStore } from '@/state/store'

type Level = Settings['trust']

/** How much NEXUS does without asking first. The rules themselves are in the service: `nexus.security.policy`. */
export const LEVELS: { id: Level; name: string; detail: string }[] = [
  { id: 'ask', name: 'Ask me first', detail: 'NEXUS shows its plan and waits for your yes before it changes a file, stops something or closes a program.' },
  { id: 'trusted', name: 'Do what I ask', detail: 'What you ask for is done at once. It only asks before it closes a program, which can lose unsaved work, and a spoken yes is enough.' },
  { id: 'full', name: 'Never ask', detail: 'Everything you ask for is done at once, closing programs too. Only where nobody else gives orders near the microphone.' },
]

/** One choice out of three. Each says in a sentence what will no longer be asked. */
export function Trust({ level, onChange }: { level: Level; onChange: (level: Level) => void }) {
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
          <span className="mt-1 block max-w-read text-note text-pretty text-soft">{detail}</span>
        </button>
      ))}
    </div>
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
    if (!(await change({ trust: level, trust_chosen: true }))) return
    if (level === 'full' || (level === 'trusted' && step.risk !== 'destructive')) await answer(plan, step, 'once')
  }
  const [, trusted, full] = LEVELS
  return (
    <div role="group" aria-label="Choose once what NEXUS does without asking" className={cx('text-note', className)}>
      <p className="text-soft">Asked every time? Choose once what NEXUS does on its own. It stays in Settings, under Permissions.</p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Button small title={trusted!.detail} onClick={() => void choose('trusted')}>{trusted!.name}</Button>
        <Button small title={full!.detail} onClick={() => void choose('full')}>{full!.name}</Button>
        <Button small tone="ghost" onClick={() => void choose('ask')}>Keep asking me</Button>
      </div>
    </div>
  )
}

/** What no choice changes. */
export const ALWAYS = 'Whatever you choose, NEXUS never touches what Windows needs to run, never takes what was not said to it for an order, and writes down everything it does. Ctrl+Alt+Backspace stops it at once.'
