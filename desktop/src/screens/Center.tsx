import { AnimatePresence, motion } from 'motion/react'
import { Maximize2, Minimize2, Square } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { CommandBar } from '@/components/CommandBar'
import { VoiceLine } from '@/components/Voice'
import { PlanCard } from '@/components/PlanCard'
import { Button, cx, IconButton, Trace } from '@/components/ui'
import { Core } from '@/core/Core'
import { api } from '@/lib/api'
import { bytes, percent, rate } from '@/lib/format'
import type { Message, Phase, Run } from '@/lib/types'
import { corePhase, useVoice } from '@/lib/voice'
import { attempt, enterImmersive, open, openChat, order, stopEverything, useStore } from '@/state/store'

const SAYS: Record<Phase, string> = {
  idle: 'Ready',
  listening: 'Listening',
  understanding: 'Understanding',
  planning: 'Planning',
  awaiting_approval: 'Waiting for you',
  executing: 'Working',
  verifying: 'Checking',
  completed: 'Done',
  failed: 'Not finished',
}

function Status() {
  const phase = useStore((state) => state.phase)
  const plan = useStore((state) => (state.current ? state.plans[state.current] : undefined))
  const runs = useStore((state) => state.runs)
  const called = useVoice((state) => state.awake)
  const assistant = useStore((state) => state.assistant)
  const awake = called || assistant?.mode === 'listening' || assistant?.mode === 'hearing'
  const active = plan?.steps.find((step) => step.state === 'running' || step.state === 'verifying')
  const alive = Object.values(runs).filter((run) => run.state === 'running')
  const waiting = plan?.steps.filter((step) => step.state === 'waiting') ?? []
  const asked = waiting[0] && (waiting.length > 1 ? `${waiting[0].title}, and ${waiting.length - 1} more` : waiting[0].title)
  const stuck = phase === 'failed' ? plan?.steps.find((step) => step.state === 'failed')?.title : undefined
  const line = active?.title ?? asked ?? (stuck && `Stopped at: ${stuck}`) ?? (alive[0] ? (alive.length > 1 ? `${alive.length} programs are running` : `${alive[0].label} is running`) : 'Nothing is running for you')
  return (
    <div className="pointer-events-none" role="status" aria-live="polite">
      <p className="wide text-[38px] leading-none font-medium tracking-[-0.02em] max-md:text-[28px]">{awake ? 'Yes?' : SAYS[phase]}</p>
      <p className="mt-2 max-w-[38ch] truncate text-[15px] text-soft">{line}</p>
    </div>
  )
}

/** The last thing NEXUS said, large, with what can be done about it. */
function Caption() {
  const messages = useStore((state) => state.messages)
  const piece = useStore((state) => state.piece)
  const heard = useVoice((state) => state.heard)
  const last = messages.at(-1)
  const said: Message | undefined = last?.role === 'nexus' ? last : undefined
  const text = piece || said?.text || (heard && last?.role === 'user' ? '' : '')
  return (
    <AnimatePresence mode="wait">
      {text && (
        <motion.div
          key={piece ? 'piece' : said?.id}
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -6 }}
          transition={{ duration: 0.32, ease: [0.2, 0.8, 0.2, 1] }}
          className="mb-4 text-center"
        >
          <p className="selectable mx-auto line-clamp-5 max-w-[58ch] text-[19px] leading-[1.45] text-balance whitespace-pre-line [text-shadow:0_1px_18px_var(--color-void)]">{text}</p>
          {!piece && said && <Follow message={said} />}
        </motion.div>
      )}
    </AnimatePresence>
  )
}

function Follow({ message }: { message: Message }) {
  const { suggestion, unclear, automation, sources } = message.data
  const options = unclear?.flatMap((item) => item.options) ?? []
  if (suggestion) return <div className="mt-3"><Button onClick={() => void order(suggestion)}>Yes, {suggestion}</Button></div>
  if (automation) return <div className="mt-3"><Button onClick={() => open('automations', 'new')}>Review the automation</Button></div>
  if (sources?.length) return <div className="mt-3"><Button tone="ghost" onClick={() => open('conversation')}>See the {sources.length} sources</Button></div>
  if (options.length)
    return (
      <div className="mt-3 flex flex-wrap justify-center gap-2">
        {options.slice(0, 5).map((option) => (
          <Button key={option.id} small onClick={() => void order(unclear?.[0]?.source ? `${unclear[0].source} ${option.label}` : option.label)}>{option.label}</Button>
        ))}
      </div>
    )
  return null
}

function Vitals() {
  const vitals = useStore((state) => state.vitals)
  const last = vitals.at(-1)
  const cpu = useMemo(() => vitals.map((reading) => reading.cpu), [vitals])
  const memory = useMemo(() => vitals.map((reading) => reading.memory), [vitals])
  if (!last) return null
  return (
    <button type="button" onClick={() => open('machine')} className="glass block w-64 rounded-2xl p-3.5 text-left transition-colors hover:border-line-strong" aria-label="Open the machine screen">
      <div className="grid grid-cols-2 gap-x-4">
        {[
          { name: 'Processor', value: last.cpu, values: cpu, note: percent(last.cpu), tone: 'var(--color-cyan)' },
          { name: 'Memory', value: last.memory, values: memory, note: percent(last.memory), tone: 'var(--color-blue)' },
        ].map(({ name, values, note, tone }) => (
          <div key={name}>
            <p className="flex items-baseline justify-between text-[13px] text-soft">{name}<span className="num text-ink">{note}</span></p>
            <Trace values={values} tone={tone} label={`${name} over the last two minutes, now ${note}`} height={30} />
          </div>
        ))}
      </div>
      <div className="mt-2.5 flex justify-between border-t border-line pt-2 text-[13px] text-soft">
        <span><span className="num text-ink">{bytes(last.disk_free)}</span> free</span>
        <span><span className="num text-ink">{rate(last.received)}</span></span>
        {last.battery !== null && <span><span className="num text-ink">{percent(last.battery)}</span>{last.charging ? ' charging' : ' battery'}</span>}
      </div>
    </button>
  )
}

function Programs({ runs }: { runs: Run[] }) {
  if (!runs.length) return null
  return (
    <ul className="glass w-64 rounded-2xl p-1.5" aria-label="Programs NEXUS started">
      {runs.map((run) => (
        <li key={run.id} className="flex items-center gap-2 rounded-xl py-1 pr-1 pl-2.5">
          <span className="size-1.5 rounded-full bg-cyan" aria-hidden />
          <button type="button" onClick={() => open('projects', run.project)} className="min-w-0 flex-1 truncate text-left text-[13px] hover:text-cyan">{run.label}</button>
          {run.port && <span className="num text-faint">:{run.port}</span>}
          <IconButton icon={Square} size={12} label={`Stop ${run.label}`} className="size-7" onClick={() => void order(`stop ${run.label}`)} />
        </li>
      ))}
    </ul>
  )
}

function Starters() {
  const [orders, setOrders] = useState<string[]>([])
  useEffect(() => {
    void attempt(api.get<{ id: string; name: string; tasks: { role: string }[] }[]>('/projects')).then((projects) => {
      const ready = projects?.find((project) => project.tasks.some((task) => task.role === 'backend'))
      setOrders([ready ? `Prepare ${ready.name}` : 'Open my browser', 'Why is my computer slow?', 'What can you do?'])
    })
  }, [])
  return (
    <div className="mb-4 flex flex-wrap justify-center gap-2">
      {orders.map((text) => (
        <button key={text} type="button" onClick={() => void order(text)} className="glass h-9 rounded-full px-4 text-sm text-soft transition-colors hover:border-line-strong hover:text-ink">{text}</button>
      ))}
    </div>
  )
}

export function Center() {
  const { phase: working, immersive, messages, piece, assistant } = useStore((state) => state)
  const phase = corePhase(working, assistant)
  const plan = useStore((state) => (state.current ? state.plans[state.current] : undefined))
  const all = useStore((state) => state.runs)
  const runs = useMemo(() => Object.values(all).filter((run) => run.state === 'running'), [all])
  const [picked, setPicked] = useState<string | null>(null)
  const quiet = !messages.length && !piece

  return (
    <section className="relative h-full min-w-0 flex-1 overflow-hidden" aria-label="Command center">
      <div className={cx('absolute inset-x-0 top-0 transition-[right,bottom] duration-700 ease-settle', immersive ? 'bottom-0' : 'bottom-24', plan && !immersive && 'lg:right-[380px]')}>
        <Core phase={phase} plan={plan} picked={picked} onPick={(step) => setPicked((before) => (before === step ? null : step))} />
      </div>
      <div className="pointer-events-none absolute inset-0 flex flex-col p-6 max-md:p-4">
        <header className="flex items-start justify-between">
          <Status />
          <div className="pointer-events-auto flex gap-1">
            {runs.length > 0 && <Button small tone="ghost" icon={Square} onClick={() => void stopEverything()}>Stop everything</Button>}
            <IconButton icon={immersive ? Minimize2 : Maximize2} label={immersive ? 'Leave the immersive view (Esc)' : 'Immersive view (F)'} onClick={() => enterImmersive(!immersive)} />
          </div>
        </header>
        <div className="flex-1" />
        <div className="flex items-end gap-5">
          {!immersive && (
            <div className="pointer-events-auto flex flex-col gap-2 max-xl:hidden">
              <Programs runs={runs} />
              <Vitals />
            </div>
          )}
          <div className={cx('min-w-0 flex-1', !immersive && (plan ? 'lg:pr-[384px]' : 'xl:pr-[276px]'))}>
            <div className="pointer-events-auto mx-auto max-w-[720px]">
              {quiet ? <Starters /> : <Caption />}
              <VoiceLine />
              <CommandBar />
            </div>
          </div>
        </div>
      </div>
      <AnimatePresence>
        {plan && !immersive && (
          <motion.aside
            key="plan"
            initial={{ x: 40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 40, opacity: 0 }}
            transition={{ duration: 0.4, ease: [0.2, 0.8, 0.2, 1] }}
            className="glass absolute top-16 right-6 flex max-h-[calc(100%-88px)] w-[360px] flex-col rounded-2xl max-lg:hidden"
          >
            <PlanCard plan={plan} picked={picked} onPick={setPicked} onClose={() => void openChat(null)} className="min-h-0" />
          </motion.aside>
        )}
      </AnimatePresence>
    </section>
  )
}
