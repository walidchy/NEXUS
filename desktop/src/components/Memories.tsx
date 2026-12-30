import { AnimatePresence, motion } from 'motion/react'
import { Download, Pencil, Pin, PinOff, Search, Trash2 } from 'lucide-react'
import { type SubmitEvent, useState } from 'react'
import { Button, Card, cx, Failure, IconButton, INPUT, Loading } from '@/components/ui'
import { api, save } from '@/lib/api'
import { when } from '@/lib/format'
import { QUICK } from '@/lib/motion'
import type { Memory as Remembered } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, toast, useStore } from '@/state/store'

function Item({ memory, onChange }: { memory: Remembered; onChange: () => void }) {
  const [text, setText] = useState<string | null>(null)
  const edit = async (changes: Partial<Pick<Remembered, 'content' | 'pinned'>>): Promise<void> => {
    if (await attempt(api.patch(`/memories/${memory.id}`, changes))) {
      setText(null)
      onChange()
    }
  }
  const remove = async (): Promise<void> => {
    await attempt(api.remove(`/memories/${memory.id}`))
    toast('Forgotten.', 'plain', () => void attempt(api.post('/memories', { content: memory.content })).then(onChange))
    onChange()
  }
  return (
    <motion.li layout="position" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, x: -12 }} transition={QUICK} className="group flex items-start gap-3.5 border-t border-line py-3.5 first:border-0">
      <span className={cx('mt-2 size-2 shrink-0 rounded-full', memory.pinned ? 'bg-brass' : 'bg-line-strong')} aria-hidden />
      {text === null ? (
        <div className="min-w-0 flex-1">
          <p className="selectable text-body">{memory.content}</p>
          <p className="mt-1 text-note text-soft">{when(memory.created_at)}{memory.pinned && <span className="text-brass">, always kept</span>}</p>
        </div>
      ) : (
        <form className="flex flex-1 gap-2" onSubmit={(event: SubmitEvent) => { event.preventDefault(); void edit({ content: text }) }}>
          <input value={text} autoFocus onChange={(event) => setText(event.target.value)} onKeyDown={(event) => event.key === 'Escape' && setText(null)} aria-label="Edit this memory" maxLength={1000} className={INPUT} />
          <Button type="submit" tone="main" disabled={!text.trim() || text === memory.content}>Save</Button>
          <Button tone="ghost" onClick={() => setText(null)}>Cancel</Button>
        </form>
      )}
      {text === null && (
        <div className="flex opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
          <IconButton icon={memory.pinned ? PinOff : Pin} size={15} label={memory.pinned ? 'Let it fade' : 'Always keep it'} onClick={() => void edit({ pinned: !memory.pinned })} />
          <IconButton icon={Pencil} size={15} label="Edit" onClick={() => setText(memory.content)} />
          <IconButton icon={Trash2} size={15} label="Forget" onClick={() => void remove()} />
        </div>
      )}
    </motion.li>
  )
}

/** Shown at first. Whoever keeps more than this looks for one of them, or asks for all. */
const SOME = 5

/** What NEXUS was asked to remember. It notes nothing by itself, so for most people this is short. */
export function Memories() {
  const finished = useStore((state) => state.changes.timeline)
  const [query, setQuery] = useState('')
  const [text, setText] = useState('')
  const [all, setAll] = useState(false)
  const [found, reload] = useLoad(() => api.get<Remembered[]>(`/memories?q=${encodeURIComponent(query)}`), `memory ${query}`, finished)
  const add = async (event: SubmitEvent): Promise<void> => {
    event.preventDefault()
    if (await attempt(api.post('/memories', { content: text.trim() }))) {
      setText('')
      reload()
    }
  }
  const rows = found.state === 'ready' ? found.data : []
  const shown = all || query ? rows : rows.slice(0, SOME)
  return (
    <Card title="Memory" aside={rows.length > 0 && <Button small tone="ghost" icon={Download} onClick={() => void attempt(save('/memories/export', 'nexus-memory.json'))}>Export</Button>}>
      <p className="max-w-read text-note text-pretty text-soft">Only what you asked NEXUS to remember: say “remember that I park on level 2”, or write it here. It notes nothing by itself, and passwords and keys are refused.</p>
      <form onSubmit={(event) => void add(event)} className="mt-3.5 flex gap-2">
        <input value={text} onChange={(event) => setText(event.target.value)} maxLength={1000} placeholder="Something to remember" aria-label="Something to remember" className={INPUT} />
        <Button type="submit" disabled={!text.trim()}>Remember</Button>
      </form>
      {(rows.length > SOME || query) && (
        <label className="relative mt-4 block w-56">
          <Search size={15} className="absolute top-1/2 left-3 -translate-y-1/2 text-faint" aria-hidden />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search" aria-label="Search memories" className={cx(INPUT, 'h-9 pl-9 text-note')} />
        </label>
      )}
      {found.state === 'loading' ? <Loading what="Remembering" /> : found.state === 'failed' ? <Failure message={found.message} retry={reload} /> : rows.length === 0 ? (
        <p className="mt-4 text-body text-soft">{query ? `Nothing holds “${query}”.` : 'Nothing is remembered yet.'}</p>
      ) : (
        <ul className="mt-3"><AnimatePresence initial={false}>{shown.map((memory) => <Item key={memory.id} memory={memory} onChange={reload} />)}</AnimatePresence></ul>
      )}
      {shown.length < rows.length && <Button small tone="ghost" onClick={() => setAll(true)}>Show all {rows.length}</Button>}
    </Card>
  )
}
