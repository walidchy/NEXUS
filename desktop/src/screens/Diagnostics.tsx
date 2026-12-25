import { CircleCheck, CircleMinus, CircleX, Download, RefreshCw, TriangleAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button, Card, cx, Failure, Loading, Meter } from '@/components/ui'
import { api } from '@/lib/api'
import { bytes, percent, when } from '@/lib/format'
import type { Diagnosis, PartState } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, toast } from '@/state/store'

const LOOK: Record<PartState, { icon: typeof CircleCheck; tone: string; word: string }> = {
  ok: { icon: CircleCheck, tone: 'text-cyan', word: 'Works' },
  warn: { icon: TriangleAlert, tone: 'text-amber', word: 'Needs attention' },
  bad: { icon: CircleX, tone: 'text-red', word: 'Does not work' },
  off: { icon: CircleMinus, tone: 'text-faint', word: 'Off' },
}

const lasted = (seconds: number): string => (seconds < 90 ? `${seconds} s` : seconds < 5400 ? `${Math.round(seconds / 60)} min` : `${(seconds / 3600).toFixed(1)} h`)

/** Every part and whether it works, the last order, recent errors, and a report that is safe to send. */
export default function Diagnostics() {
  const [turn, setTurn] = useState(0)
  const [found, reload] = useLoad(() => api.get<Diagnosis>('/diagnostics'), 'diagnostics', turn)
  const [saved, setSaved] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    const again = setInterval(() => setTurn((count) => count + 1), 4000)
    return () => clearInterval(again)
  }, [])
  if (found.state === 'loading') return <Loading what="Checking every part" />
  if (found.state === 'failed') return <Failure message={found.message} retry={reload} />
  const { parts, last, errors, usage, version, system, uptime_seconds: uptime } = found.data

  const report = async (): Promise<void> => {
    setSaving(true)
    const written = await attempt(api.post<{ path: string; bytes: number }>('/diagnostics/export'))
    setSaving(false)
    if (!written) return
    setSaved(written.path)
    toast('The report is in your Downloads folder.')
  }

  return (
    <div className="grid gap-3">
      <Card title="Parts" aside={<span className="flex items-center gap-3"><span className="num text-faint">NEXUS {version}, {system}, up {lasted(uptime)}</span><Button small tone="ghost" icon={RefreshCw} onClick={reload}>Check again</Button></span>}>
        <ul>
          {parts.map((part) => {
            const { icon: Icon, tone, word } = LOOK[part.state]
            return (
              <li key={part.id} className="flex items-start gap-3 border-t border-line py-2.5 first:border-0" data-part={part.id} data-state={part.state}>
                <Icon size={17} className={cx('mt-0.5 shrink-0', tone)} aria-hidden />
                <div className="min-w-0 flex-1"><p className="text-sm font-medium">{part.name}</p><p className="selectable text-[13px] break-words text-soft">{part.detail}</p></div>
                <span className={cx('shrink-0 text-[13px]', tone)}>{word}</span>
              </li>
            )
          })}
        </ul>
      </Card>
      <div className="grid gap-3 md:grid-cols-2">
        <Card title="This computer">
          <div className="grid gap-3 text-sm">
            <div><div className="mb-1.5 flex justify-between"><span>Processor</span><span className="num text-soft">{percent(usage.cpu)}</span></div><Meter value={usage.cpu} label="Processor" /></div>
            <div><div className="mb-1.5 flex justify-between"><span>Memory</span><span className="num text-soft">{bytes(usage.memory_used)} of {bytes(usage.memory_total)}</span></div><Meter value={usage.memory} label="Memory" /></div>
            <p className="border-t border-line pt-3 text-[13px] text-soft">NEXUS itself: <span className="num text-ink">{usage.nexus_cpu.toFixed(1)}%</span> of one processor core, <span className="num text-ink">{bytes(usage.nexus_memory)}</span> of memory, without the window.</p>
          </div>
        </Card>
        <Card title="Last order">
          {!last ? <p className="text-sm text-soft">Nothing was asked yet.</p> : (
            <div className="grid gap-2 text-sm">
              <p className="selectable">“{last.request}”</p>
              <p className={cx('selectable text-[13px]', last.state === 'completed' ? 'text-soft' : 'text-amber')}><span className="num mr-2 uppercase">{last.state}</span>{last.reply}</p>
              <ul className="border-t border-line pt-2 text-[13px] text-soft">
                {last.steps.map((step, index) => <li key={index} className="flex justify-between gap-3 py-0.5"><span className="truncate">{step.title}</span><span className={cx('num shrink-0', step.state === 'failed' ? 'text-red' : 'text-faint')}>{step.state}</span></li>)}
              </ul>
              <p className="num text-faint">{when(last.finished_at ?? last.created_at)}, {last.channel === 'voice' ? 'spoken' : last.channel}, read by the {last.by}</p>
            </div>
          )}
        </Card>
      </div>
      <Card title="Recent warnings and errors">
        {!errors.length ? <p className="text-sm text-soft">None since NEXUS started.</p> : (
          <ul className="max-h-72 overflow-auto">
            {errors.map((error, index) => (
              <li key={index} className="border-t border-line py-2 text-[13px] first:border-0">
                <p className="selectable break-words"><span className={cx('num mr-2 uppercase', error.level === 'warning' ? 'text-amber' : 'text-red')}>{error.level}</span>{error.message}</p>
                <p className="num text-faint">{when(error.at)}, {error.source}</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Report a problem">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="max-w-[60ch] text-[13px] text-soft">Saves this page and the end of the log as one text file. Passwords, keys, your name, the name of this computer, your home folder, mail and network addresses are taken out first. Read it before you send it.</p>
          <Button tone="main" icon={Download} disabled={saving} onClick={() => void report()}>Save a report</Button>
        </div>
        {saved && <p className="selectable num mt-3 border-t border-line pt-3 text-[13px] break-all text-cyan" role="status">{saved}</p>}
      </Card>
    </div>
  )
}
