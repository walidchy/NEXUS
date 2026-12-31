import { AnimatePresence, motion } from 'motion/react'
import { Cpu, Minimize2, Square } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { BetterMind } from '@/components/Brain'
import { Caption, SHORT } from '@/components/Caption'
import { CommandBar } from '@/components/CommandBar'
import { Dial, useBox, useMinute } from '@/components/Dial'
import { glance, PlanCard } from '@/components/PlanCard'
import { Button, cx, IconButton } from '@/components/ui'
import { VoiceLine } from '@/components/Voice'
import { Core } from '@/core/Core'
import { api } from '@/lib/api'
import { sentence } from '@/lib/format'
import { MOVE } from '@/lib/motion'
import type { Mark, Memory, Phase, Plan, Run } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { corePhase, isAwake, useVoice } from '@/lib/voice'
import { enterImmersive, open, openChat, order, stopEverything, useStore } from '@/state/store'

const WORKS: Partial<Record<Phase, string>> = {
  listening: 'Listening',
  understanding: 'Understanding',
  planning: 'Planning',
  awaiting_approval: 'Waiting for you',
  executing: 'Working',
  verifying: 'Checking',
}
/** How a plan ended, and for how long that stands there. An answer in words takes its place at once. */
const ENDED: Partial<Record<Phase, { says: string; lasts: number }>> = {
  completed: { says: 'Done', lasts: 20_000 },
  failed: { says: 'Not finished', lasts: 180_000 },
}

/** So many letters stand in one line at the largest size. */
const ONE_LINE = 30

/** The space under the dial for the line to write on and one line over it, less the edge of the window: in pixels. */
const BELOW = 152 - 24

/** What people wish one another at this hour, by name if there is one. */
export function greeting(moment: Date, name = ''): string {
  const hour = moment.getHours()
  const wish = hour < 5 ? 'Good night' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
  return name.trim() ? `${wish}, ${name.trim()}` : wish
}

/** Whether something that ended at that hour is still news. */
function useNews(ended: string | null, lasts: number): boolean {
  const [over, setOver] = useState(() => (ended && Date.now() - Date.parse(ended) > lasts ? ended : null))
  useEffect(() => {
    if (!ended) return
    const later = setTimeout(() => setOver(ended), lasts - (Date.now() - Date.parse(ended)))
    return () => clearTimeout(later)
  }, [ended, lasts])
  return ended !== null && ended !== over
}

/** The step it is at, what it waits for, what is done, or where it stopped. */
function stands(phase: Phase, plan: Plan | undefined): string {
  if (phase === 'completed') return plan?.steps.length === 1 ? plan.steps[0]!.title : `All ${plan?.steps.length ?? 0} steps`
  const active = plan?.steps.find((step) => step.state === 'running' || step.state === 'verifying')
  if (active) return active.title
  const waiting = plan?.steps.filter((step) => step.state === 'waiting') ?? []
  if (waiting[0]) return waiting.length > 1 ? `${waiting[0].title}, and ${waiting.length - 1} more` : waiting[0].title
  const stuck = phase === 'failed' ? plan?.steps.find((step) => step.state === 'failed') : undefined
  return stuck ? `Stopped at: ${stuck.title}` : ''
}

/** What comes within the hour, and how soon. Later ones are on the dial. */
export function soon(next: Mark | undefined, moment: Date): string {
  const minutes = next ? Math.round((Date.parse(next.at) - moment.getTime()) / 60_000) : Infinity
  if (!next || minutes > 60) return ''
  return `${sentence(next.title)}, ${minutes <= 1 ? 'now' : `in ${minutes} minutes`}`
}

/** One line, large, for what is going on: what was heard, what is being said or done, and a greeting while nothing is. */
export function Status({ marks, moment }: { marks: readonly Mark[]; moment: Date }) {
  const phase = useStore((state) => state.phase)
  const plan = useStore((state) => (state.current ? state.plans[state.current] : undefined))
  const assistant = useStore((state) => state.assistant)
  const settings = useStore((state) => state.settings)
  const called = useVoice((state) => state.awake)
  const awake = called || isAwake(assistant)
  // What was heard stands there until something is said about it. After that it is an old order.
  const heard = assistant?.mode === 'thinking' && assistant.heard ? `“${assistant.heard}”` : ''
  const end = plan?.finished_at ? ENDED[phase] : undefined
  const news = useNews(end ? plan!.finished_at : null, end?.lasts ?? 0)
  const works = WORKS[phase]
  const large = (assistant?.mode === 'speaking' && assistant.said) || heard || works || (awake ? 'I am listening' : news ? end!.says : greeting(moment, settings?.interface.name))
  const small = works || (news && !heard && !awake) ? stands(phase, plan) : heard || awake ? '' : soon(marks[0], moment)
  return (
    <div className="mb-5 text-center" role="status" aria-live="polite" data-status={phase}>
      <p className={cx('speech over-core mx-auto line-clamp-4 max-w-read text-balance', large.length > SHORT ? 'text-lead' : large.length > ONE_LINE ? 'text-title' : 'text-display max-md:text-title', heard && 'text-soft')}>{large}</p>
      {small && <p className="over-core mx-auto mt-1.5 max-w-brief truncate text-body text-soft">{small}</p>}
    </div>
  )
}

/** What NEXUS started and still runs, each with its door and a way to stop it. */
function Programs({ runs }: { runs: Run[] }) {
  if (!runs.length) return null
  return (
    <ul className="mb-4 flex flex-wrap justify-center gap-1.5" aria-label="Programs NEXUS started">
      {runs.map((run) => (
        <li key={run.id} className="glass flex h-8 max-w-64 items-center gap-2 rounded-full pr-1 pl-3 text-note">
          <span className="size-1.5 shrink-0 rounded-full bg-cyan" aria-hidden />
          <button type="button" onClick={() => open('projects', run.project)} className="min-w-0 truncate hover:text-accent-bright">{run.label}</button>
          {run.port && <span className="num text-faint">:{run.port}</span>}
          <IconButton icon={Square} size={11} label={`Stop ${run.label}`} className="size-6 rounded-full" onClick={() => void order(`stop ${run.label}`)} />
        </li>
      ))}
    </ul>
  )
}

export function Center() {
  const { phase: working, immersive, assistant } = useStore((state) => state)
  const phase = corePhase(working, assistant)
  const plan = useStore((state) => (state.current ? state.plans[state.current] : undefined))
  const all = useStore((state) => state.runs)
  const runs = useMemo(() => Object.values(all).filter((run) => run.state === 'running'), [all])
  const [picked, setPicked] = useState<string | null>(null)
  // A look that is over has its answer in words, over the line to write on. A card for it only moves the core aside.
  const card = plan && !glance(plan) ? plan : undefined
  // A memory is kept by a plan like any other, so the end of one is the moment to count again.
  const { timeline, reminders, automations } = useStore((state) => state.changes)
  const [memories] = useLoad(() => api.get<Memory[]>('/memories'), 'kept', timeline)
  const kept = memories.state === 'ready' ? memories.data.length : 0
  const moment = useMinute()
  const [ahead] = useLoad(() => api.get<Mark[]>('/day/ahead'), 'ahead', `${timeline} ${reminders} ${automations} ${moment.getTime()}`)
  const marks = ahead.state === 'ready' ? ahead.data : []
  const [spoken, setSpoken] = useState(false)
  const words = useRef<HTMLDivElement>(null)
  const { height } = useBox(words)

  return (
    <section className={cx('group/center relative min-w-0 flex-1 overflow-hidden', immersive ? 'h-full' : '-mt-11 h-[calc(100%+2.75rem)]')} aria-label="Command center">
      {/* The core makes room for a plan by moving aside, and its dial with it. Its picture keeps its size, so nothing is
          drawn again for it. In a narrow window the words of the bar on top reach its middle, and the dial stays below them. */}
      <div className={cx('absolute inset-x-0 top-0 bottom-38 transition-transform duration-(--move)', !immersive && 'max-xl:top-9', card && !immersive && 'lg:-translate-x-48')}>
        <Core phase={phase} plan={plan} kept={kept} picked={picked} onPick={(step) => setPicked((before) => (before === step ? null : step))} />
        <Dial marks={marks} moment={moment} bare={Boolean(card) && !immersive} words={height - BELOW} />
      </div>
      <div className={cx('pointer-events-none absolute inset-0 flex flex-col p-edge max-md:p-4', !immersive && 'pt-13 max-md:pt-13')}>
        <header className="pointer-events-auto flex justify-end gap-1 self-end">
          {runs.length > 0 && <Button small tone="ghost" icon={Square} onClick={() => void stopEverything()}>Stop everything</Button>}
          {/* The readings beside the dial open the machine screen. This is for a window with no room for them. */}
          {!immersive && <IconButton icon={Cpu} label="This computer" className="group-has-[[data-dial=named]]/center:hidden" onClick={() => open('machine')} />}
          {immersive && <IconButton icon={Minimize2} label="Leave the full screen (Esc)" onClick={() => enterImmersive(false)} />}
        </header>
        <div className="flex-1" />
        <div className={cx(card && !immersive && 'lg:pr-96')}>
          <div ref={words} className="pointer-events-auto mx-auto max-w-160">
            <Caption onShown={setSpoken} />
            {!spoken && <Status marks={marks} moment={moment} />}
            <Programs runs={runs} />
            <BetterMind />
            <VoiceLine quiet told={!spoken} />
            <CommandBar />
          </div>
        </div>
      </div>
      <AnimatePresence>
        {card && !immersive && (
          <motion.aside
            key="plan"
            initial={{ x: 40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 40, opacity: 0 }}
            transition={MOVE}
            className="glass absolute top-26 right-edge flex max-h-[calc(100%-8rem)] w-panel flex-col rounded-card max-lg:hidden"
          >
            <PlanCard plan={card} picked={picked} onPick={setPicked} onClose={() => void openChat(null)} className="min-h-0" />
          </motion.aside>
        )}
      </AnimatePresence>
    </section>
  )
}
