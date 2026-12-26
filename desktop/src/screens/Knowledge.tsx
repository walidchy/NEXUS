import { FileSearch, FolderOpen, FolderPlus, RefreshCw, Search, Trash2 } from 'lucide-react'
import { type SubmitEvent, useEffect, useState } from 'react'
import { Button, Card, cx, Empty, Failure, FIELD, IconButton, INPUT, Loading, Screen } from '@/components/ui'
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
      <input value={path} onChange={(event) => setPath(event.target.value)} aria-label="Folder to index" placeholder={navigator.userAgent.includes('Windows') ? 'C:\\Users\\you\\Documents' : '~/Documents'} className={cx(FIELD, 'num', first ? 'flex-1' : 'w-56')} spellCheck={false} />
      {inTauri && <Button icon={FolderOpen} onClick={() => void shell.pickFolder().then((folder) => (folder ? add(folder) : undefined))}>Browse</Button>}
      <Button type="submit" icon={FolderPlus} tone={first ? 'main' : 'plain'} disabled={!path.trim()}>Add folder</Button>
    </form>
  )
}

function Found({ found, query }: { found: Loaded<Passage[]>; query: string }) {
  if (found.state === 'loading') return <Loading what="Searching your files" />
  if (found.state === 'failed') return <p className="text-body text-red" role="alert">{found.message}</p>
  if (!found.data.length) return <Empty title={`No file holds “${query}”`}>Try fewer or simpler words. Only the folders listed on the right are read.</Empty>
  return (
    <>
      <div className="mb-3 flex items-center justify-between">
        <p className="text-note text-soft">{plural(found.data.length, 'passage')}</p>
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
  // The list below holds the newest files only. The folders know how many there are.
  const files = roots.reduce((sum, root) => sum + root.files, 0)
  const remove = async (path: string): Promise<void> => {
    await attempt(api.remove(`/knowledge/folders?path=${encodeURIComponent(path)}`))
    reload()
  }
  return (
    <Screen title="Library" lead={roots.length ? `${plural(files, 'file')} in ${plural(roots.length, 'folder')}. Only the folders you add are read, and only on this computer.` : 'Only the folders you add are read, and only on this computer.'} actions={roots.length > 0 && <><IconButton icon={RefreshCw} label="Read the folders again" disabled={progress.running} onClick={() => void attempt(api.post('/knowledge/index')).then(reload)} /><AddRoot onDone={reload} /></>}>
      {roots.length === 0 ? (
        <Empty title="Choose what NEXUS may read" action={<AddRoot first onDone={reload} />}>PDF, Word, Markdown, text, spreadsheets and code. Files that look like passwords or keys are skipped.</Empty>
      ) : (
        <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_22rem]">
          <div>
            <label className="relative block">
              <Search size={19} className="absolute top-1/2 left-4 -translate-y-1/2 text-faint" aria-hidden />
              <input value={text} onChange={(event) => setText(event.target.value)} autoFocus placeholder="Search inside your files" aria-label="Search inside your files" className={cx(INPUT, 'h-14 rounded-card pl-12 text-heading')} />
            </label>
            <div className="mt-6">
              {query ? <Found found={found} query={query} /> : (
                <ul>
                  {documents.slice(0, 60).map((document) => (
                    <li key={document.id} className="flex items-baseline gap-4 border-t border-line py-3 text-body first:border-0">
                      <span className="min-w-0 flex-1"><span className="block truncate font-medium">{document.title}</span><span className="num mt-0.5 block truncate text-faint">{place(document.path)}</span></span>
                      {document.duplicate_of !== null && <span className="text-note text-amber">Duplicate</span>}
                      <span className="num text-soft">{bytes(document.size)}</span>
                      <span className="w-32 text-right text-note text-soft">{when(document.modified * 1000)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
          <Card title="Folders" aside={<span className="text-note text-soft">{plural(passages, 'passage')}</span>}>
            {progress.running && (
              <div className="mb-3 rounded-row bg-raised p-3.5" role="status">
                <p className="text-note">Reading, {plural(progress.seen, 'file')} so far</p>
                <div className="mt-2 h-px overflow-hidden bg-line"><div className="h-full w-1/3 animate-sweep bg-cyan" /></div>
              </div>
            )}
            <ul>
              {roots.map((root) => (
                <li key={root.path} className="flex items-center gap-2 border-t border-line py-2.5 first:border-0 first:pt-1">
                  <span className="min-w-0 flex-1"><span className="num block truncate" title={root.path}>{place(root.path)}</span><span className={cx('text-note', root.exists ? 'text-soft' : 'text-amber')}>{root.exists ? plural(root.files, 'file') : 'This folder is gone'}</span></span>
                  <IconButton icon={Trash2} size={14} label={`Forget ${root.path}`} onClick={() => void remove(root.path)} />
                </li>
              ))}
            </ul>
            {duplicates > 0 && <p className="mt-3 border-t border-line pt-3 text-note text-amber">{plural(duplicates, 'file')} with the same content as another.</p>}
          </Card>
        </div>
      )}
    </Screen>
  )
}
