import { AudioLines, ArrowUp, Mic, Square, X } from 'lucide-react'
import { type SubmitEvent, useEffect, useRef, useState } from 'react'
import { BANDS, levels } from '@/lib/levels'
import { hushVoice, isAwake, toggleEar, useVoice } from '@/lib/voice'
import { change, open, order, toast, useStore } from '@/state/store'
import { cx, IconButton } from './ui'

/** The bars show the microphone itself, so a silent one is seen at once. */
function Bars({ from }: { from: Float32Array }) {
  const bars = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let frame = 0
    const draw = (): void => {
      const children = bars.current?.children ?? []
      for (let index = 0; index < children.length; index += 1) {
        const level = from[Math.floor((index / children.length) * BANDS)] ?? 0
        ;(children[index] as HTMLElement).style.transform = `scaleY(${0.12 + level * 0.88})`
      }
      frame = requestAnimationFrame(draw)
    }
    draw()
    return () => cancelAnimationFrame(frame)
  }, [from])
  return (
    <div ref={bars} className="flex h-5 items-center gap-[3px]" aria-hidden>
      {Array.from({ length: 24 }, (_, index) => <span key={index} className="h-full w-[2.5px] rounded-full bg-cyan" />)}
    </div>
  )
}

const HEARING = { opening: 'Opening the microphone', ready: 'Speak now', hearing: 'Listening', reading: 'Understanding' } as const

export function CommandBar({ autoFocus = true }: { autoFocus?: boolean }) {
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const { sending, settings, voice, assistant } = useStore((state) => state)
  const { ear, mode, speaking, awake: called } = useVoice()
  // With a service that hears by itself, the button calls it and sends it back to rest.
  const awake = called || isAwake(assistant)
  const listening = ear !== 'off' && mode === 'push'
  const past = useRef<string[]>([])
  const back = useRef(-1)

  useEffect(() => {
    const focus = ({ key, ctrlKey, metaKey }: KeyboardEvent): void => {
      const typing = document.activeElement instanceof HTMLInputElement || document.activeElement instanceof HTMLTextAreaElement
      if ((key === 'k' && (ctrlKey || metaKey)) || (key === '/' && !typing)) {
        input.current?.focus()
        input.current?.select()
        return
      }
    }
    addEventListener('keydown', focus)
    return () => removeEventListener('keydown', focus)
  }, [])

  const send = async (event: SubmitEvent): Promise<void> => {
    event.preventDefault()
    const said = text.trim()
    if (!said) return
    past.current = [said, ...past.current.filter((other) => other !== said)].slice(0, 30)
    back.current = -1
    setText('')
    hushVoice()
    if (!(await order(said))) setText(said)
  }

  const microphone = async (): Promise<void> => {
    if (!voice?.available || (!voice.ears && !voice.native)) {
      toast('Hearing is not installed yet.')
      open('settings', 'voice')
      return
    }
    if (!settings?.voice.microphone && !(await change({ voice: { microphone: true } }))) return
    toggleEar()
  }

  return (
    <form
      onSubmit={(event) => void send(event)}
      className={cx(
        'glass flex h-14 items-center gap-2 rounded-2xl pr-2 pl-2 transition-colors duration-200',
        listening ? 'border-cyan/60' : 'focus-within:border-line-strong',
      )}
    >
      <IconButton
        icon={listening ? (ear === 'hearing' ? AudioLines : Square) : Mic}
        label={listening ? 'Finish speaking' : isAwake(assistant) ? 'Go to sleep' : 'Speak'}
        aria-pressed={listening || isAwake(assistant)}
        size={19}
        onClick={() => void microphone()}
        className={cx('size-10 rounded-xl', listening ? 'bg-cyan text-void hover:bg-cyan hover:text-void' : awake && 'text-cyan')}
      />
      {listening ? (
        <div className="flex flex-1 items-center gap-4 pl-1" role="status">
          <span className="text-[15px]">{HEARING[ear]}</span>
          <Bars from={levels.heard} />
        </div>
      ) : (
        <input
          ref={input}
          value={text}
          autoFocus={autoFocus}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
            back.current = Math.max(-1, Math.min(past.current.length - 1, back.current + (event.key === 'ArrowUp' ? 1 : -1)))
            setText(past.current[back.current] ?? '')
            event.preventDefault()
          }}
          aria-label="What should NEXUS do?"
          placeholder={awake ? 'Go on, I am listening' : 'Tell NEXUS what to do'}
          spellCheck={false}
          autoComplete="off"
          maxLength={2000}
          className="h-full min-w-0 flex-1 bg-transparent px-1 text-[16px] text-ink outline-none placeholder:text-faint select-text"
        />
      )}
      {speaking && (
        <button type="button" onClick={hushVoice} className="flex items-center gap-2 rounded-lg px-2 text-[13px] text-soft hover:text-ink" aria-label="Stop speaking">
          <Bars from={levels.said} />
          <X size={14} aria-hidden />
        </button>
      )}
      {!listening && (
        <button
          type="submit"
          disabled={!text.trim() || sending}
          aria-label="Send"
          className="grid size-10 place-items-center rounded-xl bg-ink text-void transition-opacity hover:bg-white disabled:bg-raised disabled:text-faint"
        >
          <ArrowUp size={19} strokeWidth={2.2} aria-hidden />
        </button>
      )}
    </form>
  )
}
