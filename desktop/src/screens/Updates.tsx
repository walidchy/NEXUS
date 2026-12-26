import { CircleCheck, Download, RefreshCw, ShieldCheck, TriangleAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button, Card } from '@/components/ui'
import { api, inTauri } from '@/lib/api'
import { bytes, when } from '@/lib/format'
import { shell } from '@/lib/shell'
import type { Update } from '@/lib/types'
import { attempt, toast, useStore } from '@/state/store'

/** A newer NEXUS: looked for when asked, shown with its notes, checked, and installed only after a yes. */
export default function Updates() {
  const update = useStore((state) => state.update)
  const version = useStore((state) => state.version)
  const [busy, setBusy] = useState(false)
  const [sure, setSure] = useState(false)
  useEffect(() => {
    void api.get<Update>('/updates').then((found) => useStore.setState({ update: found })).catch(() => undefined)
    const off = shell.on('update-failed', () => toast('The update could not be started. Nothing was changed.', 'bad'))
    return () => void off.then((end) => end())
  }, [])
  const act = async (path: string, body?: unknown): Promise<void> => {
    setBusy(true)
    const found = await attempt(api.post<Update>(path, body))
    setBusy(false)
    if (found) useStore.setState({ update: found })
  }
  const state = update?.state ?? 'unknown'
  const share = update?.bytes ? Math.min(1, update.done / update.bytes) : 0
  return (
    <div className="grid gap-4">
      <Card title="This version" aside={<Button small icon={RefreshCw} disabled={busy || state === 'downloading'} onClick={() => void act('/updates/check')}>Look for an update</Button>}>
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1 pt-1 text-body" role="status" aria-live="polite" data-update={state}>
          <span className="figure text-ink">{update?.current ?? version}</span>
          {state === 'current' && <span className="flex items-center gap-1.5 text-cyan"><CircleCheck size={15} aria-hidden />This is the newest version.</span>}
          {state === 'available' && <span className="text-cyan">NEXUS <span className="num">{update?.latest}</span> is out.</span>}
          {state === 'failed' && <span className="flex items-center gap-1.5 text-amber"><TriangleAlert size={15} aria-hidden />{update?.problem}</span>}
          {update?.checked_at && <span className="text-note text-faint">Looked {when(update.checked_at)}</span>}
        </div>
        <p className="mt-4 max-w-read border-t border-line pt-3.5 text-note text-pretty text-soft">NEXUS asks GitHub only when you press the button, and sends nothing about you. An update replaces the program. Your settings, memory, automations, custom commands and downloaded models stay where they are.</p>
      </Card>
      {update && (state === 'available' || state === 'downloading' || state === 'ready' || (state === 'failed' && update.latest && update.notes)) && (
        <Card title={`What is new in ${update.latest}`} aside={update.published_at ? <span className="num text-faint">{when(update.published_at)}, {bytes(update.bytes)}</span> : undefined}>
          <pre className="selectable quiet-scroll max-h-80 max-w-read pt-1 font-sans text-note whitespace-pre-wrap text-soft">{update.notes || 'This release has no notes.'}</pre>
          <div className="mt-4 border-t border-line pt-4">
            {state === 'downloading' ? (
              <div className="flex items-center gap-3" role="status">
                <div className="h-1 flex-1 overflow-hidden rounded-full bg-line"><div className="h-full origin-left bg-cyan transition-transform duration-(--move)" style={{ transform: `scaleX(${share})` }} /></div>
                <span className="num text-soft">{bytes(update.done)} of {bytes(update.bytes)}</span>
              </div>
            ) : state === 'ready' ? (
              <div className="grid gap-4">
                <p className="flex items-start gap-2 text-note text-cyan"><ShieldCheck size={16} className="mt-0.5 shrink-0" aria-hidden /><span>Downloaded, and its SHA-256 is the one published with the release.<span className="selectable num mt-1 block break-all text-faint">{update.sha256}</span></span></p>
                {!inTauri ? <p className="text-note text-soft">Updates are installed from the desktop application.</p> : sure ? (
                  <div className="flex flex-wrap items-center gap-2 text-body">
                    <span>NEXUS will close, update and open again. Install {update.latest} now?</span>
                    <Button small tone="main" disabled={busy} onClick={() => void act('/updates/install', { version: update.latest })}>Install and restart</Button>
                    <Button small tone="ghost" onClick={() => setSure(false)}>Not now</Button>
                  </div>
                ) : <div><Button tone="main" onClick={() => setSure(true)}>Install {update.latest}…</Button></div>}
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-3">
                <Button tone="main" icon={Download} disabled={busy} onClick={() => void act('/updates/download')}>{state === 'failed' ? 'Try the download again' : 'Download and check it'}</Button>
                <span className="text-note text-soft">Nothing is installed yet. You are asked again before that.</span>
              </div>
            )}
          </div>
        </Card>
      )}
    </div>
  )
}
