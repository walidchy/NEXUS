import { AnimatePresence, motion } from 'motion/react'
import { AudioLines, Ear, Mic, MicOff, Moon, TriangleAlert, Volume2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { BANDS, levels } from '@/lib/levels'
import { QUICK } from '@/lib/motion'
import type { Lesson, VoiceMode, WakePhrase } from '@/lib/types'
import { callNexus, forgetVoice, isAwake, learnVoice, mute, rememberAsked, wasAsked } from '@/lib/voice'
import { change, open, useStore } from '@/state/store'
import { Button, cx } from './ui'

export const PHRASES: Record<WakePhrase, string> = { hey_jarvis: 'Hey Jarvis', wake_up_jarvis: 'Wake up Jarvis', fi9_jarvis: 'Fi9 Jarvis', hey_nexus: 'Hey Nexus' }

const MODES: Record<VoiceMode, { label: string; icon: typeof Mic; tone: string }> = {
  off: { label: 'Microphone off', icon: MicOff, tone: 'text-faint' },
  sleeping: { label: 'Waiting for its name', icon: Moon, tone: 'text-soft' },
  listening: { label: 'Listening', icon: Ear, tone: 'text-cyan' },
  hearing: { label: 'Hearing you', icon: AudioLines, tone: 'text-cyan' },
  thinking: { label: 'Understanding', icon: Mic, tone: 'text-cyan' },
  speaking: { label: 'Speaking', icon: Volume2, tone: 'text-cyan' },
  error: { label: 'Microphone problem', icon: TriangleAlert, tone: 'text-amber' },
}

/** The ways to call NEXUS that are on, in words. */
export function ways(voice: { wake_word: boolean; claps: boolean; phrases: WakePhrase[] } | undefined): string[] {
  return [voice?.wake_word && voice.phrases[0] ? `say “${PHRASES[voice.phrases[0]]}”` : '', voice?.claps ? 'clap twice' : ''].filter(Boolean)
}

/** How NEXUS can be called right now, in one sentence. */
const calls = (voice: { wake_word: boolean; claps: boolean; phrases: WakePhrase[] } | undefined): string => ways(voice).join(' or ') || 'press the microphone'

/** Sound as bars, read from `levels` on every frame and never through React. */
export function Wave({ from, bars = 28, className }: { from: Float32Array; bars?: number; className?: string }) {
  const row = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let frame = 0
    const draw = (): void => {
      const children = row.current?.children ?? []
      for (let index = 0; index < children.length; index += 1) {
        // Low voices in the middle, high ones at both ends, like a mouth.
        const band = Math.floor((Math.abs(index - (children.length - 1) / 2) / (children.length / 2)) * (BANDS - 1))
        ;(children[index] as HTMLElement).style.transform = `scaleY(${0.1 + (from[band] ?? 0) * 0.9})`
      }
      frame = requestAnimationFrame(draw)
    }
    draw()
    return () => cancelAnimationFrame(frame)
  }, [from])
  return (
    <div ref={row} className={cx('flex h-6 items-center gap-[3px]', className)} aria-hidden>
      {Array.from({ length: bars }, (_, index) => <span key={index} className="h-full w-[2.5px] rounded-full bg-current" />)}
    </div>
  )
}

/** Always in sight: whether sound reaches NEXUS, and one press to stop that. */
export function MicBadge() {
  const assistant = useStore((state) => state.assistant)
  const settings = useStore((state) => state.settings)
  if (!assistant || !settings) return null
  const { label, icon: Icon, tone } = MODES[assistant.mode]
  const open_ = assistant.microphone
  return (
    <div className="mr-1 flex items-center" data-voice={assistant.mode}>
      <button
        type="button"
        onClick={() => open('settings', 'voice')}
        title={assistant.problem || (assistant.mode === 'sleeping' ? `To call NEXUS, ${calls(settings.voice)}` : label)}
        className={cx('flex h-7 items-center gap-2 rounded-l-control pr-2 pl-2 text-note hover:bg-raised', tone)}
      >
        <span className="relative grid place-items-center">
          <Icon size={14} aria-hidden />
          {open_ && <span className={cx('absolute -top-1 -right-1 size-1.5 rounded-full', isAwake(assistant) ? 'animate-pulse bg-cyan' : 'bg-amber')} aria-hidden />}
        </span>
        <span className="max-md:sr-only">{label}</span>
      </button>
      {settings.voice.microphone && (
        <button type="button" onClick={() => void mute()} aria-label="Turn the microphone off now" title="Turn the microphone off now" className="grid h-7 w-7 place-items-center rounded-r-control text-faint hover:bg-red hover:text-void">
          <MicOff size={13} aria-hidden />
        </button>
      )}
    </div>
  )
}

const LESSON: Record<Lesson['state'], string> = { getting: 'Getting the part that tells voices apart. That is done once', listening: 'Read this aloud', reading: 'Comparing' }

/** The sentence that is to be read aloud now. */
function ReadAloud({ lesson, className }: { lesson: Lesson; className?: string }) {
  return (
    <div className={className} role="status" aria-live="polite" data-lesson={lesson.state}>
      <div className="flex items-center gap-3 text-note">
        <Wave from={levels.heard} className={lesson.state === 'listening' ? 'text-cyan' : 'text-line-strong'} />
        <span className="shrink-0 text-cyan">{LESSON[lesson.state]}</span>
        {lesson.state !== 'getting' && <span className="num shrink-0 text-soft">{lesson.step} of {lesson.of}</span>}
        <button type="button" onClick={() => void forgetVoice()} className="press pointer-events-auto ml-auto shrink-0 rounded-control px-2 py-1 text-note text-soft hover:bg-raised hover:text-ink">Stop</button>
      </div>
      {lesson.sentence && <p className="mt-1.5 text-body font-medium text-ink">“{lesson.sentence}”</p>}
      {lesson.problem && <p className="mt-1 text-note text-amber">{lesson.problem}</p>}
    </div>
  )
}

/** In Settings: let NEXUS learn the voice it belongs to, and forget it with one click. */
export function MyVoice() {
  const assistant = useStore((state) => state.assistant)
  const ready = useStore((state) => Boolean(state.voice?.native && state.voice.ears && state.settings?.voice.microphone))
  if (assistant?.lesson) return <ReadAloud lesson={assistant.lesson} className="py-3.5" />
  const known = Boolean(assistant?.knows_you)
  return (
    <div className="flex items-start justify-between gap-8 py-3.5">
      <div className="min-w-0">
        <p className="text-body font-medium">{known ? 'NEXUS knows your voice' : 'Learn my voice'}</p>
        <p className="mt-1 max-w-read text-note text-pretty text-soft">
          {known ? 'It hears you more surely, and a television less. Others can still call it. Your voice is never a permission: what NEXUS asks before it does it, it asks everybody.' : 'Read three sentences aloud, and it hears you more surely, and a television less. Only numbers that tell your voice from others are kept, in one file on this computer, and one click removes them.'}
        </p>
        {!known && assistant?.problem && ready && <p className="mt-1 text-note text-amber">{assistant.problem}</p>}
      </div>
      {known ? <Button small onClick={() => void forgetVoice()}>Forget my voice</Button> : <Button small disabled={!ready} onClick={() => void learnVoice()}>Learn my voice</Button>}
    </div>
  )
}

/** What NEXUS hears and says while it is awake, above the line to write on. `brief` leaves the words to whoever shows them,
 * and all that it offers. `quiet` leaves only the words, and says nothing at rest. `told` is for a place that says itself
 * that NEXUS is listening. */
export function VoiceLine({ brief = false, quiet = false, told = false }: { brief?: boolean; quiet?: boolean; told?: boolean }) {
  const assistant = useStore((state) => state.assistant)
  const voice = useStore((state) => state.settings?.voice)
  const native = useStore((state) => Boolean(state.voice?.native))
  const ears = useStore((state) => Boolean(state.voice?.ears))
  const [asked, setAsked] = useState(() => wasAsked('handsfree'))
  const [offered, setOffered] = useState(() => wasAsked('learn'))
  const [called, setCalled] = useState(false)
  const awake = isAwake(assistant)
  // Whoever has called it once knows what it is about.
  if (awake && assistant?.by === 'phrase' && !called) setCalled(true)
  const resting = assistant?.mode === 'sleeping'
  const said = assistant?.mode === 'speaking'
  // Asked once, here, in so many words: the first run does not ask for the microphone.
  const invited = Boolean(native && assistant?.mode === 'off' && voice && !voice.microphone && !asked)
  const offers = !brief && native && ears && resting && called && !offered && assistant.knows_you === false
  const answer = (yes: boolean): void => {
    rememberAsked('handsfree')
    setAsked(true)
    if (yes) void change({ voice: { microphone: true, wake_word: true, claps: true } })
  }
  const learn = (yes: boolean): void => {
    rememberAsked('learn')
    setOffered(true)
    if (yes) void learnVoice()
  }
  if (assistant?.lesson) return brief ? null : <ReadAloud lesson={assistant.lesson} className="mb-2 px-2" />
  return (
    <AnimatePresence initial={false}>
      {assistant && invited && (
        <motion.div key="invited" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 4 }} transition={QUICK} className="pointer-events-auto mb-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 px-2 text-note" role="group" aria-label="Hands-free" data-voice-line="invited">
          <Mic size={15} className="shrink-0 text-accent" aria-hidden />
          <span className="min-w-0 flex-1 basis-80 text-soft">Call NEXUS without touching anything? The microphone then stays open and waits for “Hey Jarvis”, “Wake up Jarvis” or two claps. Sound stays on this computer, and no sound is kept.</span>
          <button type="button" onClick={() => answer(true)} className="press chosen shrink-0 rounded-control border px-2.5 py-1 text-note text-ink hover:bg-accent/15">Turn on hands-free</button>
          <button type="button" onClick={() => answer(false)} className="press shrink-0 rounded-control px-2 py-1 text-note text-soft hover:bg-raised hover:text-ink">Not now</button>
        </motion.div>
      )}
      {assistant && offers && (
        <motion.div key="offered" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 4 }} transition={QUICK} className="pointer-events-auto mb-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 px-2 text-note" role="group" aria-label="Learn my voice" data-voice-line="offered">
          <AudioLines size={15} className="shrink-0 text-accent" aria-hidden />
          <span className="min-w-0 flex-1 basis-80 text-soft">Shall NEXUS learn your voice? You read three sentences aloud. It then hears you more surely, and a television less. What it learns stays on this computer, and one click in Settings removes it.</span>
          <button type="button" onClick={() => learn(true)} className="press chosen shrink-0 rounded-control border px-2.5 py-1 text-note text-ink hover:bg-accent/15">Learn my voice</button>
          <button type="button" onClick={() => learn(false)} className="press shrink-0 rounded-control px-2 py-1 text-note text-soft hover:bg-raised hover:text-ink">Not now</button>
        </motion.div>
      )}
      {assistant && !invited && !offers && (awake || (resting && !quiet) || assistant.mode === 'error') && (
        <motion.div
          key={awake ? 'awake' : assistant.mode}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 4 }}
          transition={QUICK}
          className="mb-2 flex min-h-9 items-center gap-3 px-2 text-note"
          role="status"
          aria-live="polite"
          data-voice-line={assistant.mode}
        >
          {awake ? (
            <>
              <Wave from={said ? levels.said : levels.heard} className={said ? 'text-accent' : 'text-cyan'} />
              <span className={cx('shrink-0', told && assistant.mode === 'listening' ? 'sr-only' : said ? 'text-accent' : 'text-cyan')}>{MODES[assistant.mode].label}</span>
              {assistant.staying && <span className="shrink-0 rounded-tag border border-line px-1.5 py-0.5 text-micro text-soft" title="It listens until you say “go to sleep”">Stays awake</span>}
              <span className="selectable min-w-0 flex-1 truncate text-soft">{assistant.problem || (brief || quiet ? (assistant.asking ? 'Say yes or no' : '') : said ? assistant.said : assistant.heard ? `“${assistant.heard}”` : assistant.asking ? 'Say yes or no' : 'Go on')}</span>
              <button type="button" onClick={() => void callNexus()} className="press pointer-events-auto shrink-0 rounded-control px-2 py-1 text-note text-soft hover:bg-raised hover:text-ink">Go to sleep</button>
            </>
          ) : assistant.mode === 'error' ? (
            <span className="flex items-center gap-2 text-amber"><TriangleAlert size={15} aria-hidden />{assistant.problem}</span>
          ) : (
            <span className="flex items-center gap-2 text-soft"><Moon size={15} aria-hidden />Resting. To call NEXUS, {calls(voice)}.</span>
          )}
        </motion.div>
      )}
    </AnimatePresence>
  )
}
