import { BellRing, Clock3, Mic, Smartphone, X } from 'lucide-react'
import { useState } from 'react'
import { Guardian, type Rules } from '@/components/Guardian'
import { PlanCard } from '@/components/PlanCard'
import { Choices, cx, Empty, Failure, Heading, IconButton, Loading, Screen } from '@/components/ui'
import { LOOKS } from '@/core/pose'
import { api } from '@/lib/api'
import { PLAN_STATE, plural, time, took, when } from '@/lib/format'
import type { Notice, Plan, PlanState, StepState } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, open, useStore } from '@/state/store'

/** How a plan ended: the mark on the line, and the colour of the word. What went well stays quiet. */
const ENDS: Record<PlanState, { look: StepState; tone: string }> = {
  planned: { look: 'pending', tone: 'text-soft' },
  waiting: { look: 'waiting', tone: 'text-amber' },
  running: { look: 'running', tone: 'text-cyan' },
  completed: { look: 'done', tone: 'text-soft' },
  failed: { look: 'failed', tone: 'text-red' },
  cancelled: { look: 'cancelled', tone: 'text-faint' },
  interrupted: { look: 'cancelled', tone: 'text-faint' },
}
const day = new Intl.DateTimeFormat(undefined, { weekday: 'long', day: 'numeric', month: 'long' })

const TABS: Record<'plans' | Rules, { label: string; lead: string }> = {
  plans: { label: 'What it did', lead: 'Every plan, what it did and what was seen afterwards.' },
  permissions: { label: 'Permissions', lead: 'What you allowed for an hour or for good. What cannot be undone still asks every single time.' },
  tools: { label: 'What it can do', lead: 'Everything NEXUS can do. What you turn off here, it cannot do.' },
  audit: { label: 'Audit log', lead: 'Every order, every permission and every result, in a log that shows when somebody changes it.' },
}

export default function Timeline() {
  const detail = useStore((state) => state.detail)
  const tab = detail in TABS ? (detail as keyof typeof TABS) : 'plans'
  return (
    <Screen title="History" lead={TABS[tab].lead}>
      <Choices label="Show" value={tab} onChange={(chosen) => open('timeline', chosen === 'plans' ? '' : chosen)} options={(Object.keys(TABS) as (keyof typeof TABS)[]).map((value) => ({ value, label: TABS[value].label }))} />
      <div className="mt-6">{tab === 'plans' ? <Plans /> : <Guardian show={tab} />}</div>
    </Screen>
  )
}

function Plans() {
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
  // The service gives the last hundred. More than that is not counted here.
  const count = plans.length === 100 ? 'The last 100 plans' : plural(plans.length, 'plan')
  return (
    <>
      {(plans.length > 0 || state !== 'all') && <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <p className="text-note text-soft">{plans.length > 0 && `${count}${state === 'completed' ? ' that finished' : state === 'failed' ? ' that did not finish' : ''}`}</p>
        <Choices label="How it ended" value={state} onChange={setState} options={[{ value: 'all', label: 'All' }, { value: 'completed', label: 'Done' }, { value: 'failed', label: 'Not finished' }]} />
      </div>}
      {upcoming.length > 0 && (
        <ul className="mb-8 flex flex-wrap gap-2" aria-label="Reminders">
          {upcoming.map((reminder) => (
            <li key={reminder.id} className="flex items-center gap-2.5 rounded-row border border-line bg-graphite py-1.5 pr-1.5 pl-3.5 text-body">
              <BellRing size={16} className="text-brass" aria-hidden />{reminder.title}<span className="num text-soft">{when(reminder.due_at ?? '')}</span>
              <IconButton icon={X} size={13} label="Remove this reminder" className="size-7" onClick={() => void attempt(api.remove(`/notifications/${reminder.id}`)).then(again)} />
            </li>
          ))}
        </ul>
      )}
      {found.state === 'loading' ? <Loading what="Reading the history" /> : found.state === 'failed' ? <Failure message={found.message} retry={reload} /> : plans.length === 0 ? (
        <Empty title="Nothing has run yet">Give NEXUS an order in the center. Its plan, permissions and results will stay here.</Empty>
      ) : (
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,52rem)_minmax(0,29rem)]">
          <div className="grid grid-cols-1 gap-8">
            {[...days].map(([date, group]) => (
              <section key={date}>
                <Heading className="mb-2">{day.format(new Date(date))}</Heading>
                <ol>
                  {group.map((plan) => {
                    const end = ENDS[plan.state]
                    return (
                      <li key={plan.id} className="group/row">
                        <button type="button" onClick={() => { setChosen(plan.id); setPicked(null) }} aria-current={shown?.id === plan.id ? 'true' : undefined} className={cx('press flex w-full items-center gap-4 rounded-row px-3 py-2.5 text-left', shown?.id === plan.id ? 'bg-raised' : 'hover:bg-graphite')}>
                          <span className="num w-11 shrink-0 text-soft">{time(plan.created_at)}</span>
                          {/* The line runs through the mark of every plan of the day: from the first one down, to the last one. */}
                          <span className="relative grid shrink-0 place-items-center self-stretch before:absolute before:-inset-y-2.5 before:left-1/2 before:w-px before:-translate-x-1/2 before:bg-line group-first/row:before:top-1/2 group-last/row:before:bottom-1/2" aria-hidden>
                            <span className="relative size-2.5 rounded-full border-2 border-void" style={{ background: LOOKS[end.look].css, boxShadow: `0 0 0 1px ${LOOKS[end.look].css}` }} />
                          </span>
                          <span className="min-w-0 flex-1 truncate text-body">{plan.request}</span>
                          {plan.origin.channel === 'voice' && <Mic size={15} className="text-faint" aria-label="Spoken" />}
                          {plan.origin.channel === 'automation' && <Clock3 size={15} className="text-faint" aria-label="Automation" />}
                          {plan.origin.channel === 'phone' && <Smartphone size={15} className="text-faint" aria-label="From a phone" />}
                          <span className={cx('w-24 shrink-0 text-right text-note', end.tone)}>{PLAN_STATE[plan.state]}</span>
                          <span className="num w-18 shrink-0 text-right whitespace-nowrap text-faint">{took(plan.created_at, plan.finished_at ?? plan.created_at)}</span>
                        </button>
                      </li>
                    )
                  })}
                </ol>
              </section>
            ))}
          </div>
          {shown && <div className="sticky top-0"><PlanCard key={shown.id} plan={shown} picked={picked} onPick={setPicked} className="max-h-[calc(100vh-14rem)] rounded-card border border-line bg-graphite" />{shown.reply && <p className="selectable mt-4 px-1 text-body whitespace-pre-line text-soft">{shown.reply}</p>}</div>}
        </div>
      )}
    </>
  )
}
