import { AnimatePresence, motion } from 'motion/react'
import { AudioLines, Ear, Mic, MicOff, Moon, TriangleAlert, Volume2 } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { BANDS, levels } from '@/lib/levels'
import type { Assistant, VoiceMode, WakePhrase } from '@/lib/types'
import { callNexus, isAwake, mute } from '@/lib/voice'
import { open, useStore } from '@/state/store'
import { cx } from './ui'

export const PHRASES: Record<WakePhrase, string> = { hey_jarvis: 'Hey Jarvis', wake_up_jarvis: 'Wake up Jarvis', hey_nexus: 'Hey Nexus' }

const MODES: Record<VoiceMode, { label: string; icon: typeof Mic; tone: string }> = {
  off: { label: 'Microphone off', icon: MicOff, tone: 'text-faint' },
  sleeping: { label: 'Waiting for its name', icon: Moon, tone: 'text-soft' },
  listening: { label: 'Listening', icon: Ear, tone: 'text-cyan' },
  hearing: { label: 'Hearing you', icon: AudioLines, tone: 'text-cyan' },
  thinking: { label: 'Understanding', icon: Mic, tone: 'text-cyan' },
  speaking: { label: 'Speaking', icon: Volume2, tone: 'text-cyan' },
  error: { label: 'Microphone problem', icon: TriangleAlert, tone: 'text-amber' },
}

/** How NEXUS can be called right now, in words. */
export function calls(assistant: Assistant | null, voice: { wake_word: boolean; claps: boolean; phrases: WakePhrase[] } | undefined): string {
  if (!assistant || !voice) return ''
  const ways = [voice.wake_word && voice.phrases[0] ? `say “${PHRASES[voice.phrases[0]]}”` : '', voice.claps ? 'clap twice' : ''].filter(Boolean)
  return ways.length ? ways.join(' or ') : 'press the microphone'
}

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
        title={assistant.problem || (assistant.mode === 'sleeping' ? `To call NEXUS, ${calls(assistant, settings.voice)}` : label)}
        className={cx('flex h-7 items-center gap-2 rounded-l-lg pr-2 pl-2 text-[13px] hover:bg-raised', tone)}
      >
        <span className="relative grid place-items-center">
          <Icon size={14} aria-hidden />
          {open_ && <span className={cx('absolute -top-1 -right-1 size-1.5 rounded-full', isAwake(assistant) ? 'animate-pulse bg-cyan' : 'bg-amber')} aria-hidden />}
        </span>
        <span className="max-md:sr-only">{label}</span>
      </button>
      {settings.voice.microphone && (
        <button type="button" onClick={() => void mute()} aria-label="Turn the microphone off now" title="Turn the microphone off now" className="grid h-7 w-7 place-items-center rounded-r-lg text-faint hover:bg-red hover:text-void">
          <MicOff size={13} aria-hidden />
        </button>
      )}
    </div>
  )
}

/** What NEXUS hears and says while it is awake, above the line to write on. */
export function VoiceLine() {
  const assistant = useStore((state) => state.assistant)
  const voice = useStore((state) => state.settings?.voice)
  const awake = isAwake(assistant)
  const resting = assistant?.mode === 'sleeping'
  const said = assistant?.mode === 'speaking'
  return (
    <AnimatePresence initial={false}>
      {assistant && (awake || resting || assistant.mode === 'error') && (
        <motion.div
          key={awake ? 'awake' : assistant.mode}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 4 }}
          transition={{ duration: 0.22 }}
          className="mb-2 flex min-h-9 items-center gap-3 px-2 text-[14px]"
          role="status"
          aria-live="polite"
          data-voice-line={assistant.mode}
        >
          {awake ? (
            <>
              <Wave from={said ? levels.said : levels.heard} className={said ? 'text-blue' : 'text-cyan'} />
              <span className="shrink-0 text-cyan">{MODES[assistant.mode].label}</span>
              <span className="selectable min-w-0 flex-1 truncate text-soft">{assistant.problem || (said ? assistant.said : assistant.heard ? `“${assistant.heard}”` : assistant.asking ? 'Say yes or no' : 'Go on')}</span>
              <button type="button" onClick={() => void callNexus()} className="pointer-events-auto shrink-0 rounded-lg px-2 py-1 text-[13px] text-faint hover:bg-raised hover:text-ink">Go to sleep</button>
            </>
          ) : assistant.mode === 'error' ? (
            <span className="flex items-center gap-2 text-amber"><TriangleAlert size={15} aria-hidden />{assistant.problem}</span>
          ) : (
            <span className="flex items-center gap-2 text-faint"><Moon size={14} aria-hidden />Resting. To call NEXUS, {calls(assistant, voice)}.</span>
          )}
        </motion.div>
      )}
    </AnimatePresence>
  )
}
