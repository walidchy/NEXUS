import { BellRing, Clock3, Mic, X } from 'lucide-react'
import { useState } from 'react'
import { PlanCard } from '@/components/PlanCard'
import { Choices, cx, Empty, Failure, IconButton, Loading, Screen } from '@/components/ui'
import { LOOKS } from '@/core/pose'
import { api } from '@/lib/api'
import { time, took, when } from '@/lib/format'
import type { Notice, Plan, PlanState, StepState } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, useStore } from '@/state/store'

const ENDS: Record<PlanState, { label: string; look: StepState }> = {
  planned: { label: 'Planned', look: 'pending' },
  waiting: { label: 'Needs you', look: 'waiting' },
  running: { label: 'Working', look: 'running' },
  completed: { label: 'Done', look: 'done' },
  failed: { label: 'Not finished', look: 'failed' },
  cancelled: { label: 'Cancelled', look: 'cancelled' },
  interrupted: { label: 'Interrupted', look: 'cancelled' },
}
const day = new Intl.DateTimeFormat(undefined, { weekday: 'long', day: 'numeric', month: 'long' })

export default function Timeline() {
  const { changes, plans: live } = useStore((state) => state)
  const [state, setState] = useState<'all' | 'completed' | 'failed'>('all')
  const [chosen, setChosen] = useState<string | null>(null)
  const [picked, setPicked] = useState<string | null>(null)
  const [found, reload] = useLoad(() => api.get<Plan[]>(`/plans?limit=100${state === 'all' ? '' : `&state=${state}`}`), `plans ${state}`, changes.timeline)
  const [reminders, again] = useLoad(() => api.get<{ upcoming: Notice[] }>('/notifications'), 'reminders', changes.reminders)
  const plans = found.state === 'ready' ? found.data : []
  const days = Map.groupBy(plans, (plan) => new Date(plan.created_at).toDateString())
  const shown = chosen ? (live[chosen] ?? plans.find((plan) => plan.id === chosen)) : plans[0]
  const upcoming = reminders.state === 'ready' ? reminders.data.upcoming : []
  return (
    <Screen title="History" lead="Every plan, what it did and what was seen afterwards." actions={<Choices label="Show" value={state} onChange={setState} options={[{ value: 'all', label: 'All' }, { value: 'completed', label: 'Done' }, { value: 'failed', label: 'Not finished' }]} />}>
      {upcoming.length > 0 && (
        <ul className="mb-6 flex flex-wrap gap-2" aria-label="Reminders">
          {upcoming.map((reminder) => (
            <li key={reminder.id} className="flex items-center gap-2.5 rounded-xl border border-line bg-graphite py-1.5 pr-1.5 pl-3 text-sm">
              <BellRing size={15} className="text-cyan" aria-hidden />{reminder.title}<span className="text-faint">{when(reminder.due_at ?? '')}</span>
              <IconButton icon={X} size={13} label="Remove this reminder" className="size-7" onClick={() => void attempt(api.remove(`/notifications/${reminder.id}`)).then(again)} />
            </li>
          ))}
        </ul>
      )}
      {found.state === 'loading' ? <Loading what="Reading the history" /> : found.state === 'failed' ? <Failure message={found.message} retry={reload} /> : plans.length === 0 ? (
        <Empty title="Nothing has run yet">Give NEXUS an order in the center. Its plan, permissions and results will stay here.</Empty>
      ) : (
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,460px)]">
          <div className="grid gap-7">
            {[...days].map(([date, group]) => (
              <section key={date}>
                <h2 className="mb-1.5 text-[13px] text-faint">{day.format(new Date(date))}</h2>
                <ol className="relative">
                  <span className="absolute top-4 bottom-4 left-[57px] w-px bg-line" aria-hidden />
                  {group.map((plan) => {
                    const end = ENDS[plan.state]
                    return (
                      <li key={plan.id}>
                        <button type="button" onClick={() => { setChosen(plan.id); setPicked(null) }} aria-current={shown?.id === plan.id ? 'true' : undefined} className={cx('flex w-full items-center gap-4 rounded-xl px-2 py-2 text-left transition-colors', shown?.id === plan.id ? 'bg-raised' : 'hover:bg-graphite')}>
                          <span className="num w-9 shrink-0 text-faint">{time(plan.created_at)}</span>
                          <span className="relative z-10 size-2.5 shrink-0 rounded-full border-2 border-void" style={{ background: LOOKS[end.look].css, boxShadow: `0 0 0 1px ${LOOKS[end.look].css}` }} aria-hidden />
                          <span className="min-w-0 flex-1 truncate text-sm">{plan.request}</span>
                          {plan.origin.channel === 'voice' && <Mic size={14} className="text-faint" aria-label="Spoken" />}
                          {plan.origin.channel === 'automation' && <Clock3 size={14} className="text-faint" aria-label="Automation" />}
                          <span className="w-24 shrink-0 text-right text-[13px] text-soft">{end.label}</span>
                          <span className="num w-16 shrink-0 text-right whitespace-nowrap text-faint">{took(plan.created_at, plan.finished_at ?? plan.created_at)}</span>
                        </button>
                      </li>
                    )
                  })}
                </ol>
              </section>
            ))}
          </div>
          {shown && <div className="sticky top-0"><PlanCard key={shown.id} plan={shown} picked={picked} onPick={setPicked} className="max-h-[calc(100vh-190px)] rounded-2xl border border-line bg-graphite" />{shown.reply && <p className="selectable mt-3 px-1 text-sm whitespace-pre-line text-soft">{shown.reply}</p>}</div>}
        </div>
      )}
    </Screen>
  )
}
