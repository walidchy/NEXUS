import { AnimatePresence, motion } from 'motion/react'
import { ExternalLink, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { CommandBar } from '@/components/CommandBar'
import { Button, cx, IconButton, RiskTag } from '@/components/ui'
import { Core } from '@/core/Core'
import { LOOKS, progress } from '@/core/pose'
import { inTauri } from '@/lib/api'
import { MOVE, QUICK, SETTLE, useStill } from '@/lib/motion'
import { type Aim, shell } from '@/lib/shell'
import type { Assistant } from '@/lib/types'
import { Letter, sends } from '@/components/Letter'
import { Covers, TrustOffer } from '@/components/Trust'
import { VoiceLine } from '@/components/Voice'
import { corePhase, hush, isAwake, useVoice, voiceAnswer } from '@/lib/voice'
import { answer, cancelPlan, start, stop, useStore } from '@/state/store'
import { small } from './window'

const OPEN = new Set(['planned', 'waiting', 'running'])
const BUSY = new Set<Assistant['mode']>(['hearing', 'thinking', 'speaking'])
/** How long the window stays once nothing is going on: long enough to read what it says. */
export const rest = (text: string): number => Math.min(20_000, 6000 + 50 * text.length)
/** After “go to sleep”, and the fade before the window is hidden. */
const GOODBYE = 900
const FADE = 160
/** Room for the shadow above what is seen, and how long something that goes may still be seen, in points and milliseconds. */
const SHADOW = 24
const GOES = 450

/** Somebody who is in the middle of a sentence is not left alone with it. */
const writes = (): boolean => {
  const field = document.activeElement
  return document.hasFocus() && field instanceof HTMLInputElement && field.value !== ''
}

/** What the card says. A spoken turn shows what NEXUS has heard so far, while the user is still speaking, and then its
 *  own words as they are heard, not before. */
export function shownText(aloud: boolean, assistant: Assistant | null, written: string): { text: string; heard: boolean } {
  if (!aloud || !assistant) return { text: written, heard: false }
  if (assistant.said) return { text: assistant.said, heard: false }
  return { text: (assistant.mode === 'hearing' || assistant.mode === 'thinking') && assistant.heard ? `“${assistant.heard}”` : '', heard: true }
}

/** NEXUS over any application: a line to write or speak on, and only what matters now above it. */
export function Overlay() {
  const { link, phase: working, messages, piece, problem, assistant } = useStore((state) => state)
  const phase = corePhase(working, assistant)
  const plan = useStore((state) => (state.current ? state.plans[state.current] : undefined))
  const ear = useVoice((state) => state.ear)
  const still = useStill()
  const [held, setHeld] = useState(false)
  const [opened, setOpened] = useState(0)
  // Called by voice, it came without the keyboard and leaves again by itself. Opened by hand, it waits.
  const [byVoice, setByVoice] = useState(false)
  // Whose words the card shows: what NEXUS says aloud, or the last answer of the conversation.
  const [aloud, setAloud] = useState(false)
  // The window is made long before it is needed. A browser has no shell that would call it.
  const [stage, setStage] = useState<'here' | 'leaving' | 'away'>(inTauri ? 'away' : 'here')
  const [calls, setCalls] = useState(0)
  const engaged = useRef(false)
  const seen = useRef<HTMLDivElement>(null)

  useEffect(() => {
    void start()
    return stop
  }, [])
  useEffect(() => {
    const show = (voice: boolean) => (): void => {
      setStage('here')
      setByVoice(voice)
      setCalls((count) => count + 1)
      if (voice) setAloud(true)
      else setOpened((count) => count + 1)
    }
    let goodbye: ReturnType<typeof setTimeout> | undefined
    // NEXUS went back to rest. After a silence, a window that somebody holds, or in which something still runs, stays.
    // Whoever sent it to rest wants to see it go, wherever their mouse lies.
    const go = (asked: unknown): void => {
      clearTimeout(goodbye)
      const stays = (): boolean => (asked === true ? writes() : engaged.current)
      goodbye = setTimeout(() => setStage((now) => (now === 'here' && !stays() ? 'leaving' : now)), GOODBYE)
    }
    const heard = [shell.on('overlay', show(false)), shell.on('called', show(true)), shell.on('dismiss', go)]
    void Promise.all(heard).then(() => small.begun()).then((missed) => { if (missed) show(missed === 'called')() })
    // However the window came back, what is on it must be seen.
    const back = (): void => setStage('here')
    addEventListener('focus', back)
    return () => {
      clearTimeout(goodbye)
      removeEventListener('focus', back)
      for (const off of heard) void off.then((end) => end())
    }
  }, [])
  useEffect(() => {
    let height = 0
    let later: ReturnType<typeof setTimeout> | undefined
    const tell = (): void => { if (height) void small.fit(height) }
    // The window gets the room for something more at once, and loses it when what went is no longer seen.
    const look = (): void => {
      const now = (seen.current?.offsetHeight ?? 0) + SHADOW
      clearTimeout(later)
      later = setTimeout(() => { height = now; tell() }, now < height ? GOES : 0)
    }
    const watch = new ResizeObserver(look)
    watch.observe(seen.current!)
    // On another screen, a point of the page may be of another size.
    addEventListener('resize', tell)
    return () => {
      clearTimeout(later)
      watch.disconnect()
      removeEventListener('resize', tell)
    }
  }, [])
  useEffect(() => {
    const press = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape') return
      hush()
      setStage('leaving')
    }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])
  useEffect(
    () =>
      useStore.subscribe((now, before) => {
        const latest = now.messages.at(-1)
        if (latest && latest !== before.messages.at(-1) && now.messages.length === before.messages.length + 1) {
          voiceAnswer(latest)
          // An answer follows its question: spoken by the service when the question was, written otherwise.
          if (latest.role === 'user') setAloud(latest.channel === 'voice' && Boolean(now.voice?.native))
        }
        const [said, heard] = [now.assistant?.said ?? '', now.assistant?.heard ?? '']
        if ((said || heard) && (said !== (before.assistant?.said ?? '') || heard !== (before.assistant?.heard ?? ''))) setAloud(true)
      }),
    [],
  )

  const running = plan !== undefined && OPEN.has(plan.state)
  const waiting = running ? plan.steps.find((step) => step.state === 'waiting') : undefined
  const active = running ? plan.steps.find((step) => step.state === 'running' || step.state === 'verifying') : undefined
  const last = messages.at(-1)
  const { text: said, heard } = shownText(aloud, assistant, piece || (last?.role === 'nexus' ? last.text : ''))
  // Listening for the next sentence is not being busy: NEXUS does that all day, and the mark near the clock shows it.
  const busy = assistant != null && (BUSY.has(assistant.mode) || assistant.asking != null)
  const settled = working === 'completed' || working === 'failed' || (byVoice && working === 'idle')
  const quiet = stage === 'here' && link === 'live' && !running && !held && ear === 'off' && !busy && settled
  useEffect(() => {
    engaged.current = running || held
  }, [running, held])
  useEffect(() => {
    if (!quiet) return
    const leave = (): void => {
      if (writes()) later = setTimeout(leave, rest(said))
      else setStage('leaving')
    }
    let later = setTimeout(leave, rest(said))
    return () => clearTimeout(later)
  }, [quiet, said, last?.id, calls])
  useEffect(() => {
    if (stage !== 'leaving') return
    const later = setTimeout(() => void small.leave().finally(() => setStage((now) => (now === 'leaving' ? 'away' : now))), still ? 0 : FADE)
    return () => clearTimeout(later)
  }, [stage, still])

  const marks = useMemo(() => plan?.steps ?? [], [plan])
  const shown = link === 'lost' ? problem : (active?.title ?? waiting?.title ?? said)
  return (
    <motion.div
      className="flex h-full flex-col justify-end p-3"
      data-overlay={stage}
      initial={false}
      animate={stage === 'here' ? { opacity: 1, y: 0 } : { opacity: 0, y: 6 }}
      transition={{ duration: still ? 0 : stage === 'here' ? QUICK.duration : FADE / 1000, ease: SETTLE }}
    >
      <div ref={seen} data-overlay-seen onPointerEnter={() => { setHeld(true); setStage('here') }} onPointerLeave={() => setHeld(false)}>
        <AnimatePresence>
          {(shown || waiting) && (
            <motion.section
              key="now"
              layout
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 10 }}
              transition={MOVE}
              className="mb-2.5 overflow-hidden rounded-card border border-line-strong bg-slab shadow-float"
              aria-live="polite"
            >
              <div className="flex gap-4 p-4">
                <div className="relative size-16 shrink-0"><Core phase={phase} labels={false} small /></div>
                <div className="min-w-0 flex-1">
                  <p className={cx('selectable line-clamp-4 text-lead text-pretty whitespace-pre-line', heard && !active && !waiting && link !== 'lost' && 'text-soft')} data-overlay-text={heard ? 'heard' : 'said'}>{shown}</p>
                  {marks.length > 1 && (
                    <div className="mt-2.5 flex items-center gap-1" role="img" aria-label={`${Math.round(progress(plan) * marks.length)} of ${marks.length} steps finished`}>
                      {marks.map((step) => <span key={step.id} title={step.title} className="h-1 flex-1 rounded-full transition-colors duration-(--move)" style={{ background: LOOKS[step.state].css }} />)}
                    </div>
                  )}
                  {plan && waiting && (
                    <>
                      {/* What the yes is for, then the yes. */}
                      {sends(waiting) ? <Letter step={waiting} className="mt-2" /> : <p className="mt-1.5 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-note text-soft"><span className="min-w-0 truncate" title={waiting.scope_label}>{waiting.scope_label}</span><RiskTag risk={waiting.risk} /></p>}
                      <Covers step={waiting} />
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        {waiting.within && <Button small tone="amber" onClick={() => void answer(plan, waiting, 'task')}>Allow in this task</Button>}
                        <Button small tone={waiting.within ? 'plain' : 'amber'} onClick={() => void answer(plan, waiting, 'once')}>{sends(waiting) ? 'Send it' : waiting.within ? 'Only this step' : 'Allow once'}</Button>
                        {waiting.rememberable && <Button small onClick={() => void answer(plan, waiting, 'hour')}>For an hour</Button>}
                        <Button small tone="ghost" onClick={() => void answer(plan, waiting, 'refuse')}>Refuse</Button>
                      </div>
                    </>
                  )}
                  {plan && waiting && <TrustOffer plan={plan} step={waiting} className="mt-3 border-t border-line pt-2.5" />}
                </div>
                <div className="-mt-1.5 -mr-1.5 flex flex-col">
                  <IconButton icon={X} size={15} label="Hide (Esc)" onClick={() => setStage('leaving')} />
                  <IconButton icon={ExternalLink} size={14} label="Open NEXUS" onClick={() => void shell.openMain()} />
                </div>
              </div>
              {running && !waiting && <div className="border-t border-line px-4 py-1.5"><Button small tone="ghost" className="-ml-2" onClick={() => void cancelPlan(plan.id)}>Cancel</Button></div>}
            </motion.section>
          )}
        </AnimatePresence>
        <div className={cx('rounded-bar bg-slab shadow-float', link !== 'live' && 'pointer-events-none opacity-60')}>{isAwake(assistant) && <div className="px-3 pt-2.5"><VoiceLine brief={Boolean(shown)} /></div>}<CommandBar key={opened} autoFocus={!byVoice} /></div>
      </div>
    </motion.div>
  )
}

/** The ring comes when the pointer has arrived, in seconds after it set out. The shell moves the window meanwhile. */
const ARRIVES = 0.22

/** The pointer of NEXUS, and a ring around the button or field it is about to use. Its window lies over every other one. */
export function Ring() {
  const [aim, setAim] = useState<Aim | null>(null)
  useEffect(() => {
    const stop = shell.onAim(setAim)
    void stop.then(() => small.begun())
    return () => void stop.then((end) => end())
  }, [])
  if (!aim) return null
  const drawn = (points: number): number => points / devicePixelRatio
  return (
    <>
      <motion.div
        key={aim.number}
        className="mark-ring absolute top-0.5 left-0.5 rounded-row"
        style={{ width: drawn(aim.width) - 4, height: drawn(aim.height) - 4 }}
        initial={{ scale: 1.06, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ ...QUICK, delay: aim.glides ? ARRIVES : 0 }}
        data-ring
      />
      {/* An arrow as every computer has one, in the colour of what is alive. The tip is at the place itself. */}
      <svg viewBox="0 0 30 34" width={30} height={34} className="pointer-events-none absolute drop-shadow-[0_0_5px_rgb(65_228_244/0.7)]" style={{ left: drawn(aim.x) - 2, top: drawn(aim.y) - 2 }} aria-hidden>
        <path d="M2 2 25 13.5 15.2 16.6 11.4 26.8Z" fill="var(--color-cyan)" stroke="var(--color-void)" strokeWidth={2.2} strokeLinejoin="round" />
      </svg>
    </>
  )
}
