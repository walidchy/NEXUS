import { FileSearch, FolderOpen, FolderPlus, RefreshCw, Search, Trash2 } from 'lucide-react'
import { type SubmitEvent, useEffect, useState } from 'react'
import { Button, Card, cx, Empty, Failure, IconButton, INPUT, Loading, Screen } from '@/components/ui'
import { api, inTauri } from '@/lib/api'
import { bytes, place, plural, when } from '@/lib/format'
import { shell } from '@/lib/shell'
import type { Knowledge as Library, Passage } from '@/lib/types'
import { type Loaded, useLoad } from '@/lib/use'
import { attempt, open, order, useStore } from '@/state/store'
import { Source } from './Conversation'

export function AddRoot({ onDone, first }: { onDone: () => void; first?: boolean }) {
  const [path, setPath] = useState('')
  const add = async (folder: string): Promise<void> => {
    if (await attempt(api.post('/knowledge/folders', { path: folder }))) {
      setPath('')
      onDone()
    }
  }
  const submit = (event: SubmitEvent): void => {
    event.preventDefault()
    if (path.trim()) void add(path.trim())
  }
  return (
    <form onSubmit={submit} className={cx('flex gap-2', first && 'w-full max-w-md')}>
      <input value={path} onChange={(event) => setPath(event.target.value)} aria-label="Folder to index" placeholder={navigator.userAgent.includes('Windows') ? 'C:\\Users\\you\\Documents' : '~/Documents'} className={cx(INPUT, !first && 'w-52')} spellCheck={false} />
      {inTauri && <Button icon={FolderOpen} onClick={() => void shell.pickFolder().then((folder) => (folder ? add(folder) : undefined))}>Browse</Button>}
      <Button type="submit" icon={FolderPlus} tone={first ? 'main' : 'plain'} disabled={!path.trim()}>Add folder</Button>
    </form>
  )
}

function Found({ found, query }: { found: Loaded<Passage[]>; query: string }) {
  if (found.state === 'loading') return <Loading what="Searching your files" />
  if (found.state === 'failed') return <p className="text-sm text-red">{found.message}</p>
  if (!found.data.length) return <Empty title="Nothing matches">No indexed file holds “{query}”. Try fewer or simpler words.</Empty>
  return (
    <>
      <div className="mb-3 flex items-center justify-between">
        <p className="text-sm text-soft">{plural(found.data.length, 'passage')}</p>
        <Button small icon={FileSearch} onClick={() => { open('conversation'); void order(`what do my files say about ${query}?`) }}>Answer from these files</Button>
      </div>
      <ul className="grid gap-2">{found.data.map((passage) => <Source key={passage.id} passage={passage} />)}</ul>
    </>
  )
}

export default function Knowledge() {
  const indexing = useStore((state) => state.indexing)
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [library, reload] = useLoad(() => api.get<Library>('/knowledge'), 'knowledge', indexing?.running ? 0 : `${indexing?.added ?? 0}-${indexing?.root ?? ''}`)
  const [found] = useLoad(() => (query ? api.get<Passage[]>(`/knowledge/search?q=${encodeURIComponent(query)}`) : Promise.resolve([])), `search ${query}`)
  useEffect(() => {
    const later = setTimeout(() => setQuery(text.trim()), 260)
    return () => clearTimeout(later)
  }, [text])
  if (library.state === 'loading') return <Screen title="Library"><Loading what="Opening the library" /></Screen>
  if (library.state === 'failed') return <Screen title="Library"><Failure message={library.message} retry={reload} /></Screen>
  const { roots, documents, passages, duplicates } = library.data
  const progress = indexing ?? library.data.progress
  const remove = async (path: string): Promise<void> => {
    await attempt(api.remove(`/knowledge/folders?path=${encodeURIComponent(path)}`))
    reload()
  }
  return (
    <Screen title="Library" lead="Only the folders you add are read, and only on this computer." actions={roots.length > 0 && <><IconButton icon={RefreshCw} label="Read the folders again" disabled={progress.running} onClick={() => void attempt(api.post('/knowledge/index')).then(reload)} /><AddRoot onDone={reload} /></>}>
      {roots.length === 0 ? (
        <Empty title="Choose what NEXUS may read" action={<AddRoot first onDone={reload} />}>PDF, Word, Markdown, text, spreadsheets and code. Files that look like passwords or keys are skipped.</Empty>
      ) : (
        <div className="grid items-start gap-5 xl:grid-cols-[1fr_340px]">
          <div>
            <label className="relative block">
              <Search size={18} className="absolute top-1/2 left-4 -translate-y-1/2 text-faint" aria-hidden />
              <input value={text} onChange={(event) => setText(event.target.value)} autoFocus placeholder="Search inside your files" aria-label="Search inside your files" className="h-13 w-full rounded-2xl border border-line bg-graphite pr-4 pl-11 text-[16px] outline-none placeholder:text-faint focus:border-cyan select-text" />
            </label>
            <div className="mt-5">
              {query ? <Found found={found} query={query} /> : (
                <ul>
                  {documents.slice(0, 60).map((document) => (
                    <li key={document.id} className="flex items-baseline gap-4 border-t border-line py-2.5 text-sm first:border-0">
                      <span className="min-w-0 flex-1"><span className="block truncate">{document.title}</span><span className="num block truncate text-faint">{place(document.path)}</span></span>
                      {document.duplicate_of !== null && <span className="text-[13px] text-amber">Duplicate</span>}
                      <span className="num text-faint">{bytes(document.size)}</span>
                      <span className="w-28 text-right text-[13px] text-faint">{when(document.modified * 1000)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
          <Card title="Folders" aside={<span className="text-[13px] text-faint">{plural(passages, 'passage')}</span>}>
            {progress.running && (
              <div className="mb-3 rounded-xl bg-raised p-3" role="status">
                <p className="text-[13px]">Reading, {plural(progress.seen, 'file')} so far</p>
                <div className="mt-2 h-px overflow-hidden bg-line"><div className="h-full w-1/3 animate-sweep bg-cyan" /></div>
              </div>
            )}
            <ul>
              {roots.map((root) => (
                <li key={root.path} className="flex items-center gap-2 border-t border-line py-1.5 first:border-0">
                  <span className="min-w-0 flex-1"><span className="num block truncate" title={root.path}>{place(root.path)}</span><span className="text-[13px] text-faint">{root.exists ? plural(root.files, 'file') : 'This folder is gone'}</span></span>
                  <IconButton icon={Trash2} size={14} label={`Forget ${root.path}`} onClick={() => void remove(root.path)} />
                </li>
              ))}
            </ul>
            {duplicates > 0 && <p className="mt-3 text-[13px] text-amber">{plural(duplicates, 'file')} with the same content as another.</p>}
          </Card>
        </div>
      )}
    </Screen>
  )
}
