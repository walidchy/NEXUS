import { AnimatePresence, motion } from 'motion/react'
import { ExternalLink, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { CommandBar } from '@/components/CommandBar'
import { Button, cx, IconButton, RiskTag } from '@/components/ui'
import { Core } from '@/core/Core'
import { LOOKS, progress } from '@/core/pose'
import { shell } from '@/lib/shell'
import { VoiceLine } from '@/components/Voice'
import { corePhase, hush, isAwake, useVoice, voiceAnswer } from '@/lib/voice'
import { answer, cancelPlan, start, stop, useStore } from '@/state/store'

const OPEN = new Set(['planned', 'waiting', 'running'])
/** How long an answer stays before the window makes room again. */
const REST = 9000

/** NEXUS over any application: a line to write or speak on, and only what matters now above it. */
export function Overlay() {
  const { link, phase: working, messages, piece, problem, assistant } = useStore((state) => state)
  const phase = corePhase(working, assistant)
  const plan = useStore((state) => (state.current ? state.plans[state.current] : undefined))
  const ear = useVoice((state) => state.ear)
  const [held, setHeld] = useState(false)
  const [opened, setOpened] = useState(0)

  useEffect(() => {
    document.documentElement.style.background = 'transparent'
    document.body.style.background = 'transparent'
    void start()
    return stop
  }, [])
  useEffect(() => {
    const off = shell.on('overlay', () => setOpened((count) => count + 1))
    return () => void off.then((end) => end())
  }, [])
  useEffect(() => {
    const press = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      hush()
      void shell.hide()
    }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])
  useEffect(
    () =>
      useStore.subscribe((now, before) => {
        const latest = now.messages.at(-1)
        if (latest && latest !== before.messages.at(-1) && now.messages.length === before.messages.length + 1) voiceAnswer(latest)
      }),
    [],
  )

  const running = plan !== undefined && OPEN.has(plan.state)
  const waiting = running ? plan.steps.find((step) => step.state === 'waiting') : undefined
  const active = running ? plan.steps.find((step) => step.state === 'running' || step.state === 'verifying') : undefined
  const last = messages.at(-1)
  const said = piece || (last?.role === 'nexus' ? last.text : '')
  const quiet = !running && !held && ear === 'off' && !isAwake(assistant) && (phase === 'completed' || phase === 'failed')
  useEffect(() => {
    if (!quiet) return
    const later = setTimeout(() => void shell.hide(), REST)
    return () => clearTimeout(later)
  }, [quiet, last?.id])

  const marks = useMemo(() => plan?.steps ?? [], [plan])
  return (
    <div className="flex h-full flex-col justify-end p-3" onPointerEnter={() => setHeld(true)} onPointerLeave={() => setHeld(false)}>
      <AnimatePresence>
        {(said || waiting || link === 'lost') && (
          <motion.section
            key="now"
            layout
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 10 }}
            transition={{ duration: 0.28, ease: [0.2, 0.8, 0.2, 1] }}
            className="mb-2.5 overflow-hidden rounded-2xl border border-line-strong bg-slab shadow-2xl shadow-black/70"
            aria-live="polite"
          >
            <div className="flex gap-4 p-4">
              <div className="relative size-16 shrink-0"><Core phase={phase} labels={false} /></div>
              <div className="min-w-0 flex-1">
                <p className="selectable line-clamp-4 text-[15px] leading-snug whitespace-pre-line">{link === 'lost' ? problem : (active?.title ?? waiting?.title ?? said)}</p>
                {marks.length > 1 && (
                  <div className="mt-2.5 flex items-center gap-1" role="img" aria-label={`${Math.round(progress(plan) * marks.length)} of ${marks.length} steps verified`}>
                    {marks.map((step) => <span key={step.id} title={step.title} className="h-1 flex-1 rounded-full transition-colors duration-300" style={{ background: LOOKS[step.state].css }} />)}
                  </div>
                )}
                {plan && waiting && (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <Button small tone="amber" onClick={() => void answer(plan, waiting, 'once')}>Allow once</Button>
                    {waiting.rememberable && <Button small onClick={() => void answer(plan, waiting, 'hour')}>For an hour</Button>}
                    <Button small tone="ghost" onClick={() => void answer(plan, waiting, 'refuse')}>Refuse</Button>
                    <span className="ml-auto flex min-w-0 items-center gap-3 text-[13px] text-soft"><span className="truncate" title={waiting.scope_label}>{waiting.scope_label}</span><RiskTag risk={waiting.risk} /></span>
                  </div>
                )}
              </div>
              <div className="-mt-1.5 -mr-1.5 flex flex-col">
                <IconButton icon={X} size={15} label="Hide (Esc)" onClick={() => void shell.hide()} />
                <IconButton icon={ExternalLink} size={14} label="Open NEXUS" onClick={() => void shell.openMain()} />
              </div>
            </div>
            {running && !waiting && <div className="border-t border-line px-4 py-1.5"><Button small tone="ghost" className="-ml-2" onClick={() => void cancelPlan(plan.id)}>Cancel</Button></div>}
          </motion.section>
        )}
      </AnimatePresence>
      <div className={cx('rounded-2xl bg-slab shadow-2xl shadow-black/70', link !== 'live' && 'pointer-events-none opacity-60')}>{isAwake(assistant) && <div className="px-2 pt-2"><VoiceLine /></div>}<CommandBar key={opened} /></div>
    </div>
  )
}

/** Around the button or field NEXUS is about to use. */
export function Ring() {
  useEffect(() => {
    document.documentElement.style.background = 'transparent'
    document.body.style.background = 'transparent'
  }, [])
  return (
    <div className="h-full p-0.5">
      <motion.div className="size-full rounded-xl border-[3px] border-cyan shadow-[0_0_0_2px_rgb(7_9_11/0.6),inset_0_0_0_2px_rgb(7_9_11/0.35)]" initial={{ scale: 1.06, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }} />
    </div>
  )
}
