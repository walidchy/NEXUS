import { api } from '@/lib/api'
import { bytes, percent } from '@/lib/format'
import type { Part, Process } from '@/lib/types'
import { useBeat } from '@/lib/seen'
import { useLoad } from '@/lib/use'
import { useStore } from '@/state/store'
import { Card, cx } from './ui'

const PARTS: Record<Part['part'], { name: string; what: string }> = {
  service: { name: 'Service', what: 'Understands, acts and listens' },
  model: { name: 'Models', what: 'Think and read speech on this computer' },
  window: { name: 'Window', what: 'With the web view that draws it' },
}
/** From this share of the processor on, it is worth saying who takes the most of it. */
const BUSY = 50
/** A part that rests takes less than one percent, and "0%" would look like a number that is missing. */
const share = (value: number): string => (value < 10 ? `${value.toFixed(1)}%` : percent(value))

/** Whether it is NEXUS that keeps the computer busy, or something else. */
export function verdict(whole: number, own: number, busiest?: Pick<Process, 'name' | 'cpu' | 'own'>): string {
  const [mine, all] = [`NEXUS takes ${share(own)} of the processor`, `The whole computer is at ${percent(whole)}`]
  // At the first look nobody has a number yet, and whoever is first in the list then takes nothing.
  if (whole < BUSY || !busiest || busiest.cpu < 1) return `${mine}. ${all}.`
  if (busiest.own) return `${mine}, more than any other program. ${all}.`
  return `${mine}. ${all}, and ${busiest.name} takes the most: ${share(busiest.cpu)}.`
}

/** What all of NEXUS takes, part by part, next to whoever else is at work. */
export function Itself({ className }: { className?: string }) {
  const whole = useStore((state) => state.vitals.at(-1)?.cpu ?? 0)
  const beat = useBeat(3000)
  const [parts] = useLoad(() => api.get<Part[]>('/machine/nexus'), 'nexus', beat)
  const [busiest] = useLoad(() => (whole < BUSY ? Promise.resolve([]) : api.get<Process[]>('/machine/processes?limit=1')), 'busiest', beat)
  if (parts.state !== 'ready') return null
  const cpu = parts.data.reduce((sum, part) => sum + part.cpu, 0)
  return (
    <Card title="NEXUS itself" className={className ?? ''} aside={<span className="num text-soft">{bytes(parts.data.reduce((sum, part) => sum + part.memory_bytes, 0))} of memory</span>}>
      <p className="text-body text-soft" role="status">{verdict(whole, cpu, busiest.state === 'ready' ? busiest.data[0] : undefined)}</p>
      <ul className="mt-3">
        {parts.data.map((part) => (
          <li key={part.part} data-own={part.part} className="flex items-baseline gap-4 border-t border-line py-2.5 text-body">
            <span className="min-w-0 flex-1">{PARTS[part.part].name}<span className="ml-2.5 text-note text-soft max-sm:hidden">{PARTS[part.part].what}</span></span>
            <span className={cx('num w-20 text-right', part.cpu > BUSY ? 'text-amber' : 'text-ink')}>{share(part.cpu)}</span>
            <span className="num w-24 text-right text-soft">{bytes(part.memory_bytes)}</span>
          </li>
        ))}
      </ul>
    </Card>
  )
}
