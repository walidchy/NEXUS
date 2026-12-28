import { Check, Download, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui'
import { api } from '@/lib/api'
import { bytes } from '@/lib/format'
import type { Download as Pack } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, useStore } from '@/state/store'

/** One optional part: what it is, how large it is, and where it stands. */
export function PackRow({ pack, fits = false }: { pack: Pack; fits?: boolean }) {
  const live = useStore((state) => state.downloads[pack.id])
  const { state, done, total, error } = { ...pack, ...live }
  const busy = state === 'downloading' || state === 'unpacking'
  return (
    <li className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line py-3.5 first:border-0 first:pt-1">
      <div className="min-w-52 flex-1">
        <p className="text-body font-medium">{pack.name}{fits && <span className="ml-2 text-note font-normal text-cyan">Fits this computer</span>}</p>
        <p className="mt-0.5 text-note text-pretty text-soft">{pack.detail} {pack.licence}.</p>
        {busy && (
          <div className="mt-2 flex items-center gap-3" role="status">
            <div className="h-1 flex-1 overflow-hidden rounded-full bg-line"><div className="h-full origin-left bg-cyan transition-transform duration-(--move)" style={{ transform: `scaleX(${total ? done / total : 0})` }} /></div>
            <span className="num text-soft">{state === 'unpacking' ? 'Unpacking' : `${bytes(done)} of ${bytes(total)}`}</span>
          </div>
        )}
        {state === 'failed' && <p className="mt-1 text-note text-red">{error}</p>}
      </div>
      {!busy && <span className="num text-faint">{bytes(state === 'ready' ? pack.bytes : pack.missing)}</span>}
      {state === 'ready' ? (
        <><span className="flex items-center gap-1.5 text-note text-cyan"><Check size={14} aria-hidden />Installed</span><Button small tone="ghost" icon={Trash2} onClick={() => void attempt(api.remove(`/downloads/${pack.id}`))}>Remove</Button></>
      ) : busy ? <Button small onClick={() => void attempt(api.remove(`/downloads/${pack.id}`))}>Stop</Button> : <Button small icon={Download} onClick={() => void attempt(api.post(`/downloads/${pack.id}`))}>{state === 'failed' ? 'Try again' : 'Get it'}</Button>}
    </li>
  )
}

export function usePacks(kinds: Pack['kind'][]): Pack[] | null {
  const version = useStore((state) => state.changes.downloads)
  const [found] = useLoad(() => api.get<Pack[]>('/downloads'), 'downloads', version)
  return found.state === 'ready' ? found.data.filter((pack) => kinds.includes(pack.kind)) : null
}

/** The model for this computer, offered under an answer that says that nobody else could give one. */
export function OfferedPack({ id }: { id: string }) {
  const pack = usePacks(['mind'])?.find((found) => found.id === id)
  return pack ? <ul className="mt-3 rounded-row border border-line bg-graphite px-3.5 pt-2.5"><PackRow pack={pack} fits /></ul> : null
}
