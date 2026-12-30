import { motion } from 'motion/react'
import { CloudAlert, FileText, Mic, Plus, Smartphone, Trash2 } from 'lucide-react'
import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { Answer } from '@/components/Answer'
import { Offered } from '@/components/Automations'
import { CommandBar } from '@/components/CommandBar'
import { OfferedPack } from '@/components/Packs'
import { Glance, glance, PlanCard } from '@/components/PlanCard'
import { Button, cx, IconButton } from '@/components/ui'
import { api } from '@/lib/api'
import { place, time, when } from '@/lib/format'
import { QUICK } from '@/lib/motion'
import type { Message, Passage } from '@/lib/types'
import { attempt, openChat, order, useStore } from '@/state/store'

/** The words that matched, marked inside the passage. */
function Marked({ text, words }: { text: string; words: string[] }) {
  if (!words.length) return text
  const pattern = new RegExp(`(${words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi')
  return text.split(pattern).map((part, index) => (index % 2 ? <mark key={index} className="rounded-tag bg-accent/25 px-0.5 text-ink">{part}</mark> : <Fragment key={index}>{part}</Fragment>))
}

function Source({ passage, number }: { passage: Passage; number?: number }) {
  // The first place is open: what it says is what was asked for.
  const [shown, setShown] = useState(number === 1)
  const where = passage.page ? `page ${passage.page}` : passage.first_line ? `line ${passage.first_line}` : ''
  return (
    <li className="rounded-row border border-line bg-graphite">
      <button type="button" aria-expanded={shown} onClick={() => setShown(!shown)} className="flex w-full items-center gap-3 rounded-row px-3.5 py-2.5 text-left text-note transition-colors hover:bg-raised/50">
        {number === undefined ? <FileText size={15} className="shrink-0 text-faint" aria-hidden /> : <span className="num grid size-5 shrink-0 place-items-center rounded-tag bg-raised">{number}</span>}
        <span className="min-w-0 flex-1 truncate">{passage.title}{passage.heading && passage.heading !== passage.title && <span className="text-faint">, {passage.heading.split(' › ').at(-1)}</span>}</span>
        {where && <span className="shrink-0 text-faint">{where}</span>}
      </button>
      {shown && (
        <div className="border-t border-line px-3.5 py-3">
          <p className="selectable max-w-read text-body whitespace-pre-line text-soft"><Marked {...passage.excerpt} /></p>
          <p className="num selectable mt-2 truncate text-faint" title={passage.path}>{place(passage.path)}</p>
        </div>
      )}
    </li>
  )
}

function Line({ message, card, said, picked, onPick }: { message: Message; card: boolean; said: string; picked: string | null; onPick: (step: string | null) => void }) {
  const plan = useStore((state) => (card && message.data.plan ? state.plans[message.data.plan] : undefined))
  const look = plan ? glance(plan) : null
  // The words of the request stand right above, in the user's own line.
  const under = !!plan && said.trim() === plan.request.trim()
  const { suggestion, sources, automation, by, notice, offer } = message.data
  if (message.role === 'user')
    return (
      <div className="flex justify-end">
        <div className="max-w-[80%] rounded-card rounded-br-tag bg-raised px-4 py-2.5">
          <p dir="auto" className="selectable text-body break-words whitespace-pre-line">{message.text}</p>
          <p className="mt-1 flex items-center justify-end gap-1.5 text-meta text-faint">{message.channel === 'voice' && <Mic size={13} aria-label="Spoken" />}{message.channel === 'phone' && <><Smartphone size={13} aria-hidden />{message.data.device ?? 'A phone'}</>}<span className="num">{time(message.created_at)}</span></p>
        </div>
      </div>
    )
  return (
    <div className="max-w-[88%]">
      {notice && <p className="mb-2 flex items-start gap-2 text-note text-pretty text-amber"><CloudAlert size={15} className="mt-0.5 shrink-0" aria-hidden />{notice}</p>}
      {by ? <Answer text={message.text} /> : message.text && <p dir="auto" className="selectable max-w-read text-body break-words whitespace-pre-line">{message.text}</p>}
      {by && <p className="mt-1 text-note text-faint">Written by {by}</p>}
      {offer && <OfferedPack id={offer} />}
      {suggestion && <Button className="mt-2.5" onClick={() => void order(suggestion)}>Yes, {suggestion}</Button>}
      {automation?.workflow && <Offered offer={automation} className="mt-2.5 max-w-read" />}
      {sources && sources.length > 0 && <ul className="mt-3 grid gap-1.5">{sources.map((source, index) => <Source key={source.id} passage={source} number={index + 1} />)}</ul>}
      {plan && (look
        ? <Glance plan={plan} step={look} className={cx('max-w-read', message.text && 'mt-2')} />
        : <PlanCard plan={plan} picked={picked} onPick={onPick} under={under} className={cx('max-h-115 rounded-card border border-line bg-graphite', message.text && 'mt-3')} />)}
    </div>
  )
}

export default function Conversation() {
  const { chats, chat, messages, piece } = useStore((state) => state)
  const [picked, setPicked] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, piece])
  // An order is announced and then answered, and both messages carry its plan. The plan is drawn with the first.
  const announced = useMemo(() => {
    const first = new Map<string, string>()
    for (const { id, data } of messages) if (data.plan && !first.has(data.plan)) first.set(data.plan, id)
    return new Set(first.values())
  }, [messages])
  const remove = async (id: string): Promise<void> => {
    await attempt(api.remove(`/conversations/${id}`))
    useStore.setState((state) => ({ chats: state.chats.filter((other) => other.id !== id) }))
    if (id === chat) await openChat(null)
  }
  return (
    <section className="flex h-full min-w-0 flex-1" aria-label="Conversation">
      <aside className="flex w-72 shrink-0 flex-col border-r border-line bg-graphite/60 max-lg:hidden">
        <div className="flex items-center justify-between px-edge pt-edge pb-4">
          <h1 className="wide text-title font-medium">Conversations</h1>
          <IconButton icon={Plus} label="New conversation" onClick={() => void openChat(null)} className="-mr-2" />
        </div>
        <ul className="quiet-scroll flex-1 px-3 pb-3">
          {chats.length === 0 && <li className="px-3 py-1 text-note text-pretty text-soft">None yet. Your conversations stay on this computer.</li>}
          {chats.map((item) => (
            <li key={item.id} className={cx('group relative rounded-row transition-colors', item.id === chat ? 'bg-raised' : 'hover:bg-raised/50')}>
              <button type="button" onClick={() => void openChat(item.id)} aria-current={item.id === chat ? 'true' : undefined} className="block w-full rounded-row px-3 py-2.5 pr-10 text-left">
                <span className={cx('block truncate text-body', item.id === chat && 'font-medium')}>{item.title}</span>
                <span className="text-note text-soft">{when(item.updated_at)}</span>
              </button>
              <IconButton icon={Trash2} size={15} label={`Delete “${item.title}”`} onClick={() => void remove(item.id)} className="absolute top-2.5 right-2 size-7 opacity-0 group-hover:opacity-100 focus-visible:opacity-100" />
            </li>
          ))}
        </ul>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="quiet-scroll min-h-0 flex-1">
          <div className="mx-auto flex min-h-full max-w-3xl flex-col gap-6 px-edge pt-edge pb-6">
            {messages.length === 0 && !piece && (
              <div className="flex flex-1 flex-col justify-end pb-4">
                <p className="wide text-display font-medium text-balance">Say what you need</p>
                <p className="mt-3 max-w-brief text-body text-pretty text-soft">In English, French or Darija. NEXUS shows its plan, does it, and checks that it worked. What it may do without asking is yours to choose, under Settings.</p>
              </div>
            )}
            {messages.map((message, index) => (
              <motion.div key={message.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={QUICK}>
                <Line message={message} card={announced.has(message.id)} said={messages[index - 1]?.role === 'user' ? messages[index - 1]!.text : ''} picked={picked} onPick={setPicked} />
              </motion.div>
            ))}
            {piece && <Answer text={piece}><span className="ml-0.5 inline-block h-4 w-2 translate-y-0.5 animate-pulse bg-cyan" aria-hidden /></Answer>}
            <div ref={end} />
          </div>
        </div>
        <div className="mx-auto w-full max-w-3xl px-edge pb-edge"><CommandBar /></div>
      </div>
    </section>
  )
}
