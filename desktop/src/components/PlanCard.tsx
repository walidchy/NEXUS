import { AnimatePresence, motion } from 'motion/react'
import { Ban, Check, ChevronDown, CircleSlash, Clock3, CornerDownLeft, Loader, Mic, ShieldQuestion, Smartphone, Undo2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { LOOKS, progress } from '@/core/pose'
import { api } from '@/lib/api'
import { took } from '@/lib/format'
import { QUICK } from '@/lib/motion'
import type { Plan, Step, StepState } from '@/lib/types'
import { answer, attempt, cancelPlan, type Choice, toast } from '@/state/store'
import { Letter, sends } from './Letter'
import { Covers, TrustOffer } from './Trust'
import { Button, cx, IconButton, RiskTag } from './ui'

/** How a step stands, in a word. */
const STATES: Record<StepState, string> = {
  pending: 'Next',
  waiting: 'Needs you',
  running: 'Working',
  verifying: 'Checking',
  done: 'Done',
  already: 'Already so',
  failed: 'Failed',
  refused: 'Refused',
  blocked: 'Not started',
  cancelled: 'Cancelled',
  undone: 'Undone',
}
/** The word for one step. Only a step that was looked at again, and found as it should be, is called verified. */
export const standing = (state: StepState, checked: boolean, allowed = false): string =>
  state === 'pending' && allowed ? 'Allowed' : state === 'done' && checked ? 'Verified' : STATES[state]

const OPEN = new Set(['planned', 'waiting', 'running'])

function Mark({ step, number }: { step: Step; number: number }) {
  const { css } = LOOKS[step.state]
  const sign = {
    done: <Check size={13} strokeWidth={2.6} />,
    already: <Check size={13} strokeWidth={2.6} />,
    failed: <X size={13} strokeWidth={2.6} />,
    refused: <Ban size={12} strokeWidth={2.2} />,
    blocked: <CircleSlash size={12} strokeWidth={2.2} />,
    cancelled: <CircleSlash size={12} strokeWidth={2.2} />,
    undone: <Undo2 size={12} strokeWidth={2.2} />,
    verifying: <Loader size={13} className="animate-spin" />,
    running: <Loader size={13} className="animate-spin" />,
  }[step.state as string]
  const solid = step.state === 'done' || step.state === 'already'
  return (
    <span
      className={cx('num relative z-10 grid size-6 shrink-0 place-items-center rounded-full border transition-colors duration-(--move)', solid ? 'text-void' : 'bg-graphite')}
      style={{ borderColor: css, color: solid ? undefined : css, background: solid ? css : undefined }}
      aria-hidden
    >
      {sign ?? number}
    </span>
  )
}

function Approval({ plan, step }: { plan: Plan; step: Step }) {
  const [sent, setSent] = useState(false)
  const give = (choice: Choice): void => {
    setSent(true)
    void answer(plan, step, choice).then(() => setSent(false))
  }
  return (
    <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={QUICK} className="overflow-hidden">
      <div className="mt-2.5 rounded-row border border-amber/35 bg-amber/[0.07] p-3.5">
        {sends(step) ? <Letter step={step} /> : (
          <div className="flex flex-wrap items-center justify-between gap-2 text-note">
            <span className="min-w-0 truncate text-ink" title={step.scope_label}>{step.scope_label}</span>
            <RiskTag risk={step.risk} />
          </div>
        )}
        <Covers step={step} />
        <div className="mt-3 flex flex-wrap gap-1.5">
          {step.within && <Button small tone="amber" disabled={sent} onClick={() => give('task')}>Allow in this task</Button>}
          <Button small tone={step.within ? 'plain' : 'amber'} disabled={sent} onClick={() => give('once')}>{sends(step) ? 'Send it' : step.within ? 'Only this step' : 'Allow once'}</Button>
          {step.rememberable && (
            <>
              <Button small disabled={sent} onClick={() => give('hour')}>For an hour</Button>
              <Button small disabled={sent} onClick={() => give('always')}>Always</Button>
            </>
          )}
          <Button small tone="ghost" disabled={sent} onClick={() => give('refuse')}>Refuse</Button>
        </div>
        <TrustOffer plan={plan} step={step} className="mt-3 border-t border-amber/20 pt-2.5" />
      </div>
    </motion.div>
  )
}

function Row({ plan, step, number, last, picked, onPick }: { plan: Plan; step: Step; number: number; last: boolean; picked: boolean; onPick: (id: string | null) => void }) {
  const [undoing, setUndoing] = useState(false)
  const row = useRef<HTMLLIElement>(null)
  useEffect(() => {
    if (picked) row.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [picked])
  const detail = step.evidence.length > 0 || step.error !== null
  const quiet = step.state === 'pending' || step.state === 'cancelled' || step.state === 'blocked'
  const undo = async (): Promise<void> => {
    setUndoing(true)
    const done = await attempt(api.post<{ summary: string }>(`/plans/${plan.id}/steps/${step.id}/undo`))
    if (done) toast(done.summary)
    setUndoing(false)
  }
  return (
    <li ref={row} className="relative flex gap-3 pb-4 last:pb-0">
      {!last && <span className="absolute top-6 bottom-0 left-3 w-px bg-line" aria-hidden />}
      <Mark step={step} number={number} />
      <div className="min-w-0 flex-1 pt-0.5">
        <button
          type="button"
          onClick={() => onPick(picked ? null : step.id)}
          aria-expanded={detail ? picked : undefined}
          className="flex w-full items-baseline justify-between gap-3 rounded-tag text-left"
        >
          <span className={cx('text-body leading-snug', quiet && 'text-soft')}>{step.title}</span>
          <span className="flex shrink-0 items-center gap-1.5 text-note" style={{ color: quiet ? 'var(--color-faint)' : LOOKS[step.state].css }}>
            {standing(step.state, step.evidence.length > 0, step.allowed)}
            {detail && <ChevronDown size={13} aria-hidden className={cx('text-faint transition-transform', picked && 'rotate-180')} />}
          </span>
        </button>
        {step.summary && step.state !== 'failed' && <p className="mt-0.5 truncate text-note text-soft" title={step.summary}>{step.summary}</p>}
        {step.error && (
          <p className="mt-1 text-note text-red">
            {step.error}
            {step.hint && <span className="block text-soft">{step.hint}</span>}
          </p>
        )}
        <AnimatePresence initial={false}>
          {step.state === 'waiting' && <Approval key="ask" plan={plan} step={step} />}
          {picked && step.evidence.length > 0 && (
            <motion.ul key="proof" initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={QUICK} className="overflow-hidden">
              {step.evidence.map((proof, index) => (
                <li key={index} className="mt-1.5 flex items-start gap-2 text-note text-soft">
                  {proof.ok ? <Check size={13} className="mt-1 shrink-0 text-cyan" aria-label="Seen" /> : <X size={13} className="mt-1 shrink-0 text-red" aria-label="Not seen" />}
                  <span className="min-w-0">
                    {proof.label}
                    {proof.detail && <span className="num block truncate text-faint" title={proof.detail}>{proof.detail}</span>}
                  </span>
                  {proof.took_ms > 0 && <span className="num ml-auto shrink-0 text-faint">{Math.round(proof.took_ms)} ms</span>}
                </li>
              ))}
            </motion.ul>
          )}
        </AnimatePresence>
        {step.undoable && (step.state === 'done' || step.state === 'already') && (
          <Button small tone="ghost" icon={Undo2} className="mt-1 -ml-2" disabled={undoing} onClick={() => void undo()}>Undo</Button>
        )}
      </div>
    </li>
  )
}

/** Where a request came from. */
const ORIGINS = { typed: [CornerDownLeft, 'Typed'], voice: [Mic, 'Spoken'], phone: [Smartphone, 'From a phone'], automation: [Clock3, 'Automation'] } as const

/** One look that is over: the clock, the weather, the machine. The answer is what counts, and stands beside it. */
export const glance = (plan: Plan): Step | null => {
  const [step, ...more] = plan.steps
  const looked = step && more.length === 0 && step.risk === 'read_only' && (step.state === 'done' || step.state === 'already')
  return looked && plan.state === 'completed' && !step.error && !step.undoable ? step : null
}

/** A look in one line: what was looked at, what was found, and how long it took. */
export function Glance({ plan, step, className }: { plan: Plan; step: Step; className?: string }) {
  return (
    <p className={cx('flex min-w-0 items-center gap-2 text-note text-soft', className)} aria-label={`Plan: ${plan.request}`}>
      <Check size={13} strokeWidth={2.6} className="shrink-0 text-cyan" aria-hidden />
      <span className="shrink-0 text-ink">{step.title}</span>
      {step.summary && <span className="min-w-0 truncate" title={step.summary}>{step.summary}</span>}
      {plan.finished_at && <span className="num ml-auto shrink-0 text-faint">{took(plan.created_at, plan.finished_at)}</span>}
    </p>
  )
}

/** A request, its steps and what was seen after each one. Questions are answered in place. */
export function PlanCard({ plan, picked, onPick, onClose, under, className }: {
  plan: Plan
  picked: string | null
  onPick: (id: string | null) => void
  onClose?: () => void
  /** It stands right under the words of the request, which then are not said twice. */
  under?: boolean
  className?: string
}) {
  const running = OPEN.has(plan.state)
  const done = progress(plan)
  const [From, from] = ORIGINS[plan.origin.channel]
  // What cannot be undone is only ever confirmed on its own, when its turn comes.
  const open = plan.steps.filter(
    (step) => (step.state === 'waiting' || (step.state === 'pending' && step.decision === 'ask' && !step.allowed)) && step.risk !== 'destructive',
  )
  const allowAll = async (): Promise<void> => {
    // The steps that come later first: once the first one starts, the plan moves on.
    for (const step of open.toReversed()) await answer(plan, step, 'once')
  }
  return (
    <article className={cx('flex min-h-0 flex-col', className)} aria-label={`Plan: ${plan.request}`}>
      <header className="flex items-start gap-2 px-5 pt-4 pb-3.5">
        <div className="min-w-0 flex-1">
          {!under && <p className="selectable text-body leading-snug font-medium text-pretty">{plan.request}</p>}
          <p className={cx('flex flex-wrap items-center gap-x-3 gap-y-0.5 text-note text-soft', !under && 'mt-1.5')}>
            <span className="inline-flex items-center gap-1.5">
              <From size={13} aria-hidden />{from}
            </span>
            <span>{Math.round(done * plan.steps.length)} of {plan.steps.length} finished</span>
            {plan.finished_at && <span className="num">{took(plan.created_at, plan.finished_at)}</span>}
            {plan.origin.by === 'model' && <span>Read by the model</span>}
          </p>
        </div>
        {onClose && !running && <IconButton icon={X} label="Close this plan" onClick={onClose} className="-mt-1 -mr-1.5" />}
      </header>
      <div className="mx-5 h-px bg-line" aria-hidden>
        <div className="h-full origin-left bg-cyan transition-transform duration-(--move)" style={{ transform: `scaleX(${done})` }} />
      </div>
      {running && open.length > 1 && (
        <div className="flex items-center justify-between gap-3 px-5 pt-3.5">
          <span className="flex items-center gap-2 text-note text-amber"><ShieldQuestion size={15} aria-hidden />{open.length} steps need you</span>
          <Button small tone="amber" onClick={() => void allowAll()}>Allow all once</Button>
        </div>
      )}
      <ol className="quiet-scroll min-h-0 flex-1 px-5 py-4">
        {plan.steps.map((step, index) => (
          <Row key={step.id} plan={plan} step={step} number={index + 1} last={index === plan.steps.length - 1} picked={picked === step.id} onPick={onPick} />
        ))}
      </ol>
      {running && (
        <footer className="border-t border-line px-5 py-2.5">
          <Button small tone="ghost" icon={X} className="-ml-2" onClick={() => void cancelPlan(plan.id)}>Cancel this plan</Button>
        </footer>
      )}
    </article>
  )
}
