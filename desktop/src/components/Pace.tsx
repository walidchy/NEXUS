import type { ReactNode } from 'react'
import { Card, cx } from '@/components/ui'
import { drawnBy, renderer } from '@/core/renderer'
import { bytes, percent } from '@/lib/format'
import type { Diagnosis, StageId, Timing } from '@/lib/types'

/** From this share on, a computer has too much to do. */
const FULL = 90
const seconds = (ms: number): string => `${(ms / 1000).toFixed(1)} s`

/** The four parts of a wait, in the order in which they come. The brightest is the one that is not work of this computer. */
const STAGES: Record<StageId, { name: (service: string) => string; tone: string }> = {
  ending: { name: () => 'Sure that you have finished', tone: 'bg-line-strong' },
  reading: { name: () => 'Reading your words', tone: 'bg-blue' },
  thinking: { name: (service) => service || 'Thinking', tone: 'bg-cyan' },
  voice: { name: () => 'Making the voice', tone: 'bg-ink' },
}

function Wait({ timing }: { timing: Timing }) {
  const { stages, total_ms: total, service } = timing
  return (
    <figure className="mt-4">
      <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" aria-hidden>
        {stages.map(({ id, ms }) => <span key={id} className={cx('h-full min-w-1', STAGES[id].tone)} style={{ flexGrow: ms, flexBasis: 0 }} />)}
      </div>
      <figcaption className="mt-3 flex flex-wrap gap-x-6 gap-y-1.5 text-note text-soft">
        {stages.map(({ id, ms }) => (
          <span key={id} className="flex items-center gap-2"><span className={cx('size-2 rounded-full', STAGES[id].tone)} aria-hidden />{STAGES[id].name(service)}<span className="num text-ink">{seconds(ms)}</span></span>
        ))}
        <span className="ml-auto max-sm:ml-0">In all <span className="num text-ink">{seconds(total)}</span></span>
      </figcaption>
    </figure>
  )
}

/** One reading: what it is, and what it was. */
export function Reading({ name, children, warn = false }: { name: string; children: ReactNode; warn?: boolean }) {
  return <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-0.5 border-t border-line py-2.5 text-body first:border-0 first:pt-1"><dt>{name}</dt><dd className={warn ? 'text-amber' : 'text-soft'}>{children}</dd></div>
}

/** Whether it is the connection, the service or this computer that one waits for, and who has the processor now. */
export function Pace({ timing, usage }: Pick<Diagnosis, 'timing' | 'usage'>) {
  const others = usage.busiest.filter(({ own }) => !own).slice(0, 3)
  return (
    <Card title="Why it takes as long as it does">
      {timing && (
        <>
          <p className={cx('max-w-read text-body text-pretty', (timing.why === 'line' || timing.why === 'computer') && 'text-amber')}>{timing.text}</p>
          {timing.stages.length > 0 && <Wait timing={timing} />}
        </>
      )}
      <dl className={cx(timing && 'mt-4 border-t border-line pt-1.5')}>
        {timing?.journey_ms != null && (
          <Reading name={`To ${timing.service} and back`} warn={timing.why === 'line'}><span className="num">{timing.journey_ms}</span> ms, {timing.lost ? `${timing.lost} lost in the last hour` : 'none lost in the last hour'}</Reading>
        )}
        <Reading name="Processor now" warn={usage.cpu >= FULL}><span className="num">{percent(usage.cpu)}</span>, of which NEXUS <span className="num">{percent(usage.nexus_cpu)}</span>{others.map(({ name, cpu }) => `, ${name} ${percent(cpu)}`)}</Reading>
        <Reading name="Memory now" warn={usage.memory >= FULL}><span className="num">{bytes(usage.memory_used)}</span> of {bytes(usage.memory_total)}, of which NEXUS <span className="num">{bytes(usage.nexus_memory)}</span></Reading>
        <Reading name="Graphics" warn={renderer().processor}>{drawnBy()}</Reading>
      </dl>
    </Card>
  )
}
