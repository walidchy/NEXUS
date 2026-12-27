import { CircleCheck, CircleMinus, CircleX, Download, RefreshCw, TriangleAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import { standing } from '@/components/PlanCard'
import { Button, Card, cx, Failure, Loading, Meter } from '@/components/ui'
import { api } from '@/lib/api'
import { bytes, PLAN_STATE, percent, when } from '@/lib/format'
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
    <div className="grid gap-4">
      <Card title="Parts" aside={<span className="flex items-center gap-3"><span className="num text-soft max-sm:hidden">NEXUS {version}, {system}, up {lasted(uptime)}</span><Button small tone="ghost" icon={RefreshCw} onClick={reload}>Check again</Button></span>}>
        <ul>
          {parts.map((part) => {
            const { icon: Icon, tone, word } = LOOK[part.state]
            return (
              <li key={part.id} className="flex items-start gap-3.5 border-t border-line py-3 first:border-0 first:pt-1" data-part={part.id} data-state={part.state}>
                <Icon size={18} className={cx('mt-0.5 shrink-0', tone)} aria-hidden />
                <div className="min-w-0 flex-1"><p className="text-body font-medium">{part.name}</p><p className="selectable mt-0.5 text-note break-words text-soft">{part.detail}</p></div>
                <span className={cx('shrink-0 text-note', tone)}>{word}</span>
              </li>
            )
          })}
        </ul>
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="This computer">
          <div className="grid gap-4 pt-1 text-body">
            <div><div className="mb-2 flex justify-between"><span>Processor</span><span className="num text-soft">{percent(usage.cpu)}</span></div><Meter value={usage.cpu} label="Processor" /></div>
            <div><div className="mb-2 flex justify-between"><span>Memory</span><span className="num text-soft">{bytes(usage.memory_used)} of {bytes(usage.memory_total)}</span></div><Meter value={usage.memory} label="Memory" /></div>
            <p className="border-t border-line pt-3.5 text-note text-soft">NEXUS itself: <span className="num text-ink">{usage.nexus_cpu.toFixed(1)}%</span> of one processor core, <span className="num text-ink">{bytes(usage.nexus_memory)}</span> of memory, without the window.</p>
          </div>
        </Card>
        <Card title="Last order">
          {!last ? <p className="text-body text-soft">Nothing was asked yet.</p> : (
            <div className="grid gap-2.5 pt-1 text-body">
              <p className="selectable font-medium">“{last.request}”</p>
              <p className="selectable text-note text-soft"><span className={cx('mr-2 font-medium', last.state === 'completed' ? 'text-cyan' : 'text-amber')}>{PLAN_STATE[last.state]}</span>{last.reply}</p>
              <ul className="border-t border-line pt-2.5 text-note text-soft">
                {last.steps.map((step, index) => <li key={index} className="flex justify-between gap-3 py-0.5"><span className="truncate">{step.title}</span><span className={cx('shrink-0', step.state === 'failed' ? 'text-red' : 'text-faint')}>{standing(step.state, step.checked)}</span></li>)}
              </ul>
              <p className="text-note text-faint">{when(last.finished_at ?? last.created_at)}, {last.channel === 'voice' ? 'spoken' : last.channel}, read by the {last.by}</p>
            </div>
          )}
        </Card>
      </div>
      <Card title="Recent warnings and errors">
        {!errors.length ? <p className="text-body text-soft">None since NEXUS started.</p> : (
          <ul className="max-h-72 overflow-auto">
            {errors.map((error, index) => (
              <li key={index} className="border-t border-line py-2.5 text-note first:border-0 first:pt-1">
                <p className="selectable break-words"><span className={cx('mr-2 font-medium', error.level === 'warning' ? 'text-amber' : 'text-red')}>{error.level === 'warning' ? 'Warning' : 'Error'}</span>{error.message}</p>
                <p className="mt-0.5 text-faint">{when(error.at)}, <span className="num">{error.source}</span></p>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Report a problem">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="max-w-read text-note text-pretty text-soft">Saves this page and the end of the log as one text file. Passwords, keys, your name, the name of this computer, your home folder, mail and network addresses are taken out first. Read it before you send it.</p>
          <Button tone="main" icon={Download} disabled={saving} onClick={() => void report()}>Save a report</Button>
        </div>
        {saved && <p className="selectable num mt-4 border-t border-line pt-3.5 break-all text-cyan" role="status">{saved}</p>}
      </Card>
    </div>
  )
}
