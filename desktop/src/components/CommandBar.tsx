import { AudioLines, ArrowUp, Mic, Square, X } from 'lucide-react'
import { type SubmitEvent, useEffect, useRef, useState } from 'react'
import { sentence } from '@/lib/format'
import { BANDS, levels } from '@/lib/levels'
import { hushVoice, isAwake, toggleEar, useVoice } from '@/lib/voice'
import { change, open, order, toast, useStore, warm } from '@/state/store'
import { cx, IconButton } from './ui'
import { ways } from './Voice'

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
        // The line to write on shows where the keyboard is by its own edge: the field inside it has none.
        'glass flex h-13 items-center gap-2 rounded-bar px-1.5 transition-colors',
        listening ? 'border-cyan/60' : 'hover:border-line-strong has-[input:focus-visible]:border-accent/60',
      )}
    >
      <IconButton
        icon={listening ? (ear === 'hearing' ? AudioLines : Square) : Mic}
        label={listening ? 'Finish speaking' : isAwake(assistant) ? 'Go to sleep' : 'Speak'}
        aria-pressed={listening || isAwake(assistant)}
        size={19}
        onClick={() => void microphone()}
        className={cx('size-10 rounded-full', listening ? 'bg-cyan text-void hover:bg-cyan hover:text-void' : awake && 'text-cyan')}
      />
      {listening ? (
        <div className="flex flex-1 items-center gap-4 pl-1" role="status">
          <span className="text-body">{HEARING[ear]}</span>
          <Bars from={levels.heard} />
        </div>
      ) : (
        <input
          ref={input}
          value={text}
          autoFocus={autoFocus}
          onChange={(event) => {
            if (!text && event.target.value) warm()
            setText(event.target.value)
          }}
          onKeyDown={(event) => {
            if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
            back.current = Math.max(-1, Math.min(past.current.length - 1, back.current + (event.key === 'ArrowUp' ? 1 : -1)))
            setText(past.current[back.current] ?? '')
            event.preventDefault()
          }}
          aria-label="What should NEXUS do?"
          placeholder={awake ? 'Or write it here' : assistant?.mode === 'sleeping' && ways(settings?.voice).length ? sentence(`${ways(settings?.voice).join(', ')}, or write here`) : 'Tell NEXUS what to do'}
          spellCheck={false}
          autoComplete="off"
          maxLength={20000}
          className="h-full min-w-0 flex-1 bg-transparent px-1 text-heading text-ink outline-none placeholder:text-faint select-text"
        />
      )}
      {speaking && (
        <button type="button" onClick={hushVoice} className="press flex h-10 items-center gap-2 rounded-control px-2 text-note text-soft hover:text-ink" aria-label="Stop speaking">
          <Bars from={levels.said} />
          <X size={14} aria-hidden />
        </button>
      )}
      {!listening && (
        <button
          type="submit"
          disabled={!text.trim() || sending}
          aria-label="Send"
          className="press grid size-10 place-items-center rounded-full bg-accent text-void hover:bg-accent-bright disabled:bg-transparent disabled:text-line-strong"
        >
          <ArrowUp size={19} strokeWidth={2.2} aria-hidden />
        </button>
      )}
    </form>
  )
}
