import { AnimatePresence, motion } from 'motion/react'
import { Download, Pencil, Pin, PinOff, Search, Trash2 } from 'lucide-react'
import { type SubmitEvent, useState } from 'react'
import { Button, Choices, cx, Empty, Failure, IconButton, INPUT, Loading, Screen } from '@/components/ui'
import { api, save } from '@/lib/api'
import { plural, when } from '@/lib/format'
import { QUICK } from '@/lib/motion'
import type { Memory as Remembered } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, toast } from '@/state/store'

const KINDS = { fact: 'Fact', preference: 'Preference', alias: 'Name', episode: 'What happened' } as Record<string, string>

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
      <span className={cx('mt-2 size-2 shrink-0 rounded-full', memory.pinned ? 'bg-cyan' : 'bg-line-strong')} aria-hidden />
      {text === null ? (
        <div className="min-w-0 flex-1">
          <p className="selectable text-body">{memory.content}</p>
          <p className="mt-1 text-note text-soft">{KINDS[memory.type] ?? memory.type}, {memory.source === 'you' ? 'you said so' : 'NEXUS noted it'}, {when(memory.created_at)}{memory.pinned && <span className="text-cyan">, always kept</span>}</p>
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

export default function Memory() {
  const [kind, setKind] = useState('all')
  const [query, setQuery] = useState('')
  const [text, setText] = useState('')
  const [found, reload] = useLoad(() => api.get<Remembered[]>(`/memories?q=${encodeURIComponent(query)}${kind === 'all' ? '' : `&type=${kind}`}`), `memory ${kind} ${query}`)
  const add = async (event: SubmitEvent): Promise<void> => {
    event.preventDefault()
    if (await attempt(api.post('/memories', { content: text.trim() }))) {
      setText('')
      reload()
    }
  }
  return (
    <Screen
      title="Memory"
      lead="Only what you asked NEXUS to remember: say “remember that …”. It notes nothing by itself, and passwords and keys are refused."
      actions={<Button icon={Download} onClick={() => void attempt(save('/memories/export', 'nexus-memory.json'))}>Export</Button>}
    >
      <form onSubmit={(event) => void add(event)} className="flex max-w-3xl gap-2">
        <input value={text} onChange={(event) => setText(event.target.value)} maxLength={1000} placeholder="Tell NEXUS something to remember" aria-label="Something to remember" className={cx(INPUT, 'h-11')} />
        <Button type="submit" tone="main" className="h-11" disabled={!text.trim()}>Remember</Button>
      </form>
      <div className="mt-8 flex max-w-3xl flex-wrap items-center justify-between gap-3">
        <Choices label="Kind" value={kind} onChange={setKind} options={[{ value: 'all', label: 'All' }, { value: 'fact', label: 'Facts' }, { value: 'preference', label: 'Preferences' }, { value: 'alias', label: 'Names' }, { value: 'episode', label: 'History' }]} />
        <label className="relative w-56">
          <Search size={15} className="absolute top-1/2 left-3 -translate-y-1/2 text-faint" aria-hidden />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search" aria-label="Search memories" className={cx(INPUT, 'h-9 pl-9 text-note')} />
        </label>
      </div>
      <div className="mt-4 max-w-3xl">
        {found.state === 'loading' ? <Loading what="Remembering" /> : found.state === 'failed' ? <Failure message={found.message} retry={reload} /> : found.data.length === 0 ? (
          <Empty title={query ? `Nothing holds “${query}”` : kind === 'all' ? 'Nothing is remembered yet' : 'Nothing of this kind yet'}>{query ? 'Try another word, or fewer of them.' : 'Say “remember that my exam is in January”, or write it in the line above. NEXUS also notes what it did for you, so you can ask about it later.'}</Empty>
        ) : (
          <>
            <p className="mb-1 text-note text-soft">{plural(found.data.length, 'memory', 'memories')}{query ? ` with “${query}”` : ''}</p>
            <ul><AnimatePresence initial={false}>{found.data.map((memory) => <Item key={memory.id} memory={memory} onChange={reload} />)}</AnimatePresence></ul>
          </>
        )}
      </div>
    </Screen>
  )
}
