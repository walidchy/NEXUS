import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { MOVE } from '@/lib/motion'
import type { Message } from '@/lib/types'
import { useVoice } from '@/lib/voice'
import { open, order, useStore } from '@/state/store'
import { Lines } from './Answer'
import { Offered } from './Automations'
import { Button, cx } from './ui'

/** How long the words stay over the core once the voice has ended. */
export const AFTER_THE_VOICE = 3000
/** And when nobody says them: as long as it takes to read them. */
export const reading = (text: string): number => Math.min(40_000, 5000 + text.length * 55)
/** An answer of so many letters is set as large as a title. */
export const SHORT = 110
/** What was said longer ago is no news when the page opens. */
const OLD = 60_000

const optionsOf = (message: Message) => message.data.unclear?.flatMap((item) => item.options) ?? []

/** Whether NEXUS waits for something that is chosen under its words. */
const waits = (message: Message): boolean =>
  Boolean(message.data.suggestion || message.data.automation?.workflow || message.data.offer || optionsOf(message).length)

/** Whether the words have left the core. The conversation keeps them. `busy` is the last moment somebody did something with
 * them: a pointer that only happens to lie there does nothing. */
function useGone(said: Message | undefined, busy: number): boolean {
  const read = useStore((state) => state.read)
  const aloud = useStore((state) => state.assistant?.mode === 'speaking')
  const here = useVoice((state) => state.speaking)
  const speaks = aloud || here
  const spoken = useRef<string | null>(null)
  const [old] = useState(() => (said && Date.now() - Date.parse(said.created_at) > OLD ? said.id : null))
  const [again, setAgain] = useState(0)
  useEffect(() => {
    if (speaks && said) spoken.current = said.id
  }, [speaks, said])
  useEffect(() => {
    if (!said || speaks || waits(said) || read === said.id) return
    const heard = spoken.current === said.id && busy < Date.parse(said.created_at)
    const later = setTimeout(() => {
      // Whoever has marked something is about to copy it.
      if (getSelection()?.toString()) setAgain(again + 1)
      else useStore.setState({ read: said.id })
    }, heard ? AFTER_THE_VOICE : reading(said.text))
    return () => clearTimeout(later)
  }, [said, speaks, busy, read, again])
  return said === undefined || read === said.id || (old === said.id && !speaks)
}

/** An answer in as many lines as there is room for over the core, and a way to the rest of it when there is more. */
function Words({ text, whole }: { text: string; whole: boolean }) {
  const shown = useRef<HTMLParagraphElement>(null)
  const [more, setMore] = useState(false)
  // Only the page knows how many lines a text takes in this window.
  useLayoutEffect(() => setMore(shown.current !== null && shown.current.scrollHeight > shown.current.clientHeight + 2), [text])
  return (
    <>
      <p ref={shown} className={cx('selectable speech over-core mx-auto line-clamp-5 max-w-read text-balance whitespace-pre-line [@media(min-height:760px)]:line-clamp-8', text.length > SHORT ? 'text-lead' : 'text-title')}><Lines text={text} /></p>
      {whole && more && <div className="mt-2"><Button small tone="ghost" onClick={() => open('conversation')}>Read all of it</Button></div>}
    </>
  )
}

function Follow({ message }: { message: Message }) {
  const { suggestion, unclear, automation, sources, notice, offer } = message.data
  const options = optionsOf(message)
  if (suggestion) return <div className="mt-3"><Button onClick={() => void order(suggestion)}>Yes, {suggestion}</Button></div>
  if (automation?.workflow) return <Offered offer={automation} className="glass mx-auto mt-3 max-w-read" />
  if (sources?.length) return <div className="mt-3"><Button tone="ghost" onClick={() => open('conversation')}>See the {sources.length} sources</Button></div>
  if (offer) return <div className="mt-3"><Button onClick={() => open('settings', 'model')}>Choose who thinks</Button></div>
  if (notice) return <p className="over-core mx-auto mt-3 max-w-read text-note text-balance text-amber">{notice}</p>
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

/** The last thing NEXUS said, large, with what can be done about it. It leaves when it was heard, or read. `onShown` is told
 * whether anything stands there, so that whoever waits behind it does not speak at the same time. */
export function Caption({ onShown }: { onShown?: (shown: boolean) => void }) {
  const last = useStore((state) => state.messages.at(-1))
  const piece = useStore((state) => state.piece)
  const [busy, setBusy] = useState(0)
  const said = last?.role === 'nexus' ? last : undefined
  const gone = useGone(said, busy)
  const text = piece || (gone ? '' : said?.text)
  const shown = Boolean(text)
  useEffect(() => onShown?.(shown), [onShown, shown])
  return (
    // Somebody who cannot see it is told once, when the last word is there.
    <div role="status" aria-live="polite" aria-busy={Boolean(piece)}>
      <AnimatePresence mode="wait">
        {text && (
          <motion.div
            key={piece ? 'piece' : said?.id}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={MOVE}
            className="mb-4 text-center"
            // Once a second is enough, and a page that moves under a pointer that rests is no movement of it.
            onPointerMove={(event) => (event.movementX || event.movementY) && Date.now() - busy > 1000 && setBusy(Date.now())}
          >
            <Words text={text} whole={!piece} />
            {!piece && said && <Follow message={said} />}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
