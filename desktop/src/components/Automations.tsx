import { Play, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Button, Card, cx, Failure, IconButton, Loading, RiskTag, Switch } from '@/components/ui'
import { api } from '@/lib/api'
import { when } from '@/lib/format'
import type { Automation, AutomationOffer, Review } from '@/lib/types'
import { type Loaded, useLoad } from '@/lib/use'
import { attempt, change, toast, useStore } from '@/state/store'

const EXACTLY = 'It does exactly this without asking. If a step changes, it stops and asks you again.'

function useAutomations(): [Loaded<Automation[]>, () => void] {
  const version = useStore((state) => state.changes.automations)
  return useLoad(() => api.get<Automation[]>('/automations'), 'automations', version)
}

function Steps({ steps }: Pick<Review, 'steps'>) {
  if (!steps.length) return <p className="text-body text-soft">It tells you something, and does nothing else.</p>
  return (
    <ul className="quiet-scroll max-h-60">
      {steps.map((step, index) => (
        <li key={index} className="flex items-center justify-between gap-4 border-t border-line py-2 text-body first:border-0 first:pt-0">
          <span className="min-w-0"><span className="block truncate font-medium">{step.title}</span><span className="block truncate text-note text-soft">{step.scope}</span></span>
          <RiskTag risk={step.risk} />
        </li>
      ))}
    </ul>
  )
}

/** An order with a schedule, as it was understood: every step, and one button. A spoken yes does the same. */
export function Offered({ offer, className }: { offer: AutomationOffer; className?: string }) {
  const [found] = useAutomations()
  const kept = found.state === 'ready' ? found.data.find((row) => row.enabled && row.summary === offer.workflow.summary) : undefined
  const turnOn = (): void => {
    void attempt(api.post('/automations/begin', { workflow: offer.workflow, approved: offer.steps.map((step) => step.fingerprint) })).then((done) => done && toast('It is on.'))
  }
  return (
    <section aria-label={offer.when} className={cx('rounded-card border border-line bg-graphite p-4 text-left', className)}>
      <Steps steps={offer.steps} />
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        {kept ? <p className="text-note text-cyan">It is on{kept.next_run ? `. Next: ${when(kept.next_run)}` : ''}</p> : (
          <>
            <Button tone="main" onClick={turnOn}>Turn it on</Button>
            {offer.steps.length > 0 && <p className="min-w-48 flex-1 text-note text-pretty text-soft">{EXACTLY}</p>}
          </>
        )}
      </div>
    </section>
  )
}

function Row({ automation, paused, reload }: { automation: Automation; paused: boolean; reload: () => void }) {
  const [review, setReview] = useState<Review | null>(null)
  const { id, name, enabled, running } = automation
  const enable = async ({ steps }: Review): Promise<void> => {
    if (await attempt(api.post(`/automations/${id}/enable`, { approved: steps.map((step) => step.fingerprint) }))) toast('It is on.')
    setReview(null)
  }
  const turn = async (on: boolean): Promise<void> => {
    if (!on) return void attempt(api.post(`/automations/${id}/disable`))
    const found = await attempt(api.get<Review>(`/automations/${id}/review`))
    // What only tells you something touches nothing, so there is nothing to look at first.
    if (found && !found.steps.length && !found.problems.length) await enable(found)
    else if (found) setReview(found)
  }
  const remove = async (): Promise<void> => {
    if (!(await attempt(api.remove(`/automations/${id}`).then(() => true)))) return
    reload()
    const { summary, nodes } = automation
    toast('Deleted.', 'plain', () => void attempt(api.post('/automations', { name, summary, nodes })).then(reload))
  }
  const next = running ? 'It is running now' : enabled && paused ? 'It waits, like all of them' : enabled && automation.next_run ? `Next: ${when(automation.next_run)}` : ''
  return (
    <li className="border-t border-line first:border-0">
      <div className="flex items-start gap-1">
        <div className="min-w-0 flex-1 pr-2"><Switch on={enabled} label={name} detail={[automation.when.join(', '), next].filter(Boolean).join('. ')} onChange={(on) => void turn(on)} /></div>
        <IconButton icon={Play} size={15} label={`Run “${name}” now`} disabled={running} className="mt-3" onClick={() => void attempt(api.post(`/automations/${id}/run`)).then((run) => run && toast('Running.'))} />
        <IconButton icon={Trash2} size={15} label={`Delete “${name}”`} className="mt-3" onClick={() => void remove()} />
      </div>
      {review && (
        <div className="mb-4 rounded-row bg-raised p-4" role="group" aria-label="What it will do without asking">
          <Steps steps={review.steps} />
          {review.problems.map((problem) => <p key={problem} className="mt-3 text-body text-red">{problem}</p>)}
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
            {!review.problems.length && <Button tone="main" autoFocus onClick={() => void enable(review)}>Turn it on</Button>}
            <Button tone="ghost" onClick={() => setReview(null)}>Not now</Button>
            {!review.problems.length && <p className="min-w-48 flex-1 text-note text-pretty text-soft">{EXACTLY}</p>}
          </div>
        </div>
      )}
    </li>
  )
}

/** What NEXUS does by itself. An automation is made by saying it, so there is nothing to draw here. */
export function Automations() {
  const paused = useStore((state) => state.settings?.automations_paused ?? false)
  const [found, reload] = useAutomations()
  return (
    <Card title="Automations">
      <p className="max-w-read text-note text-pretty text-soft">What NEXUS does by itself. Say when and what, “every weekday at 9, give me my briefing”, and say yes to it.</p>
      {found.state === 'loading' ? <Loading what="Reading your automations" /> : found.state === 'failed' ? <Failure message={found.message} retry={reload} /> : found.data.length === 0 ? (
        <p className="mt-4 text-body text-soft">Nothing runs by itself yet.</p>
      ) : (
        <>
          <ul className="mt-1">{found.data.map((automation) => <Row key={automation.id} automation={automation} paused={paused} reload={reload} />)}</ul>
          {(paused || found.data.length > 1) && <div className="border-t border-line"><Switch on={!paused} label={paused ? 'All of them are paused' : 'They may run'} detail="One switch for all of them. While it is off, none of them starts." onChange={(may) => void change({ automations_paused: !may })} /></div>}
        </>
      )}
    </Card>
  )
}
