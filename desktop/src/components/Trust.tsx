import { cx } from '@/components/ui'
import type { Settings } from '@/lib/types'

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
    <div role="radiogroup" aria-label="What NEXUS does without asking" className="grid gap-1.5">
      {LEVELS.map(({ id, name, detail }) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={level === id}
          onClick={() => onChange(id)}
          className={cx('rounded-xl border px-3.5 py-2.5 text-left transition-colors', level === id ? 'border-cyan/60 bg-cyan/[0.07]' : 'border-line hover:border-line-strong')}
        >
          <span className="block text-sm font-medium">{name}</span>
          <span className="mt-0.5 block max-w-[62ch] text-[13px] text-soft">{detail}</span>
        </button>
      ))}
    </div>
  )
}

/** What no choice changes. */
export const ALWAYS = 'Whatever you choose, NEXUS never touches what Windows needs to run, asks again for an order it only overheard, and writes down everything it does. Ctrl+Alt+Backspace stops it at once.'
