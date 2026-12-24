import { Search, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Card, cx, IconButton, INPUT, Loading, Meter, Screen, Trace } from '@/components/ui'
import { api } from '@/lib/api'
import { bytes, percent, rate, span } from '@/lib/format'
import type { Port, Process } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { open, order, useStore } from '@/state/store'

function Reading({ name, value, detail, values, top, tone }: { name: string; value: string; detail: string; values: number[]; top?: number; tone?: string }) {
  return (
    <section className="rounded-2xl border border-line bg-graphite p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-sm text-soft">{name}</h2>
        <p className="num text-lg text-ink">{value}</p>
      </div>
      <div className="mt-3"><Trace values={values} height={64} label={`${name} over the last two minutes, now ${value}`} {...(top === undefined ? {} : { top })} {...(tone ? { tone } : {})} /></div>
      <p className="mt-2 text-[13px] text-faint">{detail}</p>
    </section>
  )
}

export default function Machine() {
  const { machine, vitals } = useStore((state) => state)
  const last = vitals.at(-1)
  const beat = Math.floor((last?.at ?? 0) / 3)
  const [processes] = useLoad(() => api.get<Process[]>('/machine/processes'), 'processes', beat)
  const [ports] = useLoad(() => api.get<Port[]>('/machine/ports'), 'ports', Math.floor(beat / 2))
  const [wanted, setWanted] = useState('')
  const lines = useMemo(
    () => ({
      cpu: vitals.map((reading) => reading.cpu),
      memory: vitals.map((reading) => reading.memory),
      received: vitals.map((reading) => reading.received),
      disk: vitals.map((reading) => reading.disk),
    }),
    [vitals],
  )
  if (!last || !machine) return <Screen title="Machine"><Loading what="Reading this computer" /></Screen>
  const busiest = Math.max(100_000, ...lines.received) * 1.15
  const rows = processes.state === 'ready' ? processes.data.filter((process) => process.name.toLowerCase().includes(wanted.toLowerCase())).slice(0, 40) : []
  const close = (name: string): void => {
    open('center')
    void order(`stop ${name}`)
  }
  return (
    <Screen title="Machine" lead={`${machine.host}, ${machine.system}, ${machine.cores} cores and ${bytes(machine.memory)} of memory. On for ${span(last.uptime)}.`}>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Reading name="Processor" value={percent(last.cpu)} values={lines.cpu} detail={`${last.processes} processes`} />
        <Reading name="Memory" value={percent(last.memory)} values={lines.memory} tone="var(--color-blue)" detail={`${bytes(last.memory_used)} of ${bytes(last.memory_total)} in use`} />
        <Reading name="Network" value={rate(last.received)} values={lines.received} top={busiest} detail={`Sending ${rate(last.sent)}`} />
        <Reading name="Disk" value={percent(last.disk)} values={lines.disk} tone="var(--color-blue)" detail={`${bytes(last.disk_free)} free of ${bytes(last.disk_total)}`} />
      </div>
      {last.cores && last.cores.length > 1 && (
        <Card className="mt-3" title="Cores">
          <div className="grid gap-x-6 gap-y-3" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))' }}>
            {last.cores.map((core, index) => (
              <div key={index}>
                <p className="mb-1.5 flex justify-between text-[13px] text-soft">Core {index + 1}<span className="num text-ink">{percent(core)}</span></p>
                <Meter value={core} label={`Core ${index + 1}`} />
              </div>
            ))}
          </div>
        </Card>
      )}
      <div className="mt-3 grid items-start gap-3 xl:grid-cols-[1.6fr_1fr]">
        <Card
          title="Programs"
          aside={
            <label className="relative w-48">
              <Search size={14} className="absolute top-1/2 left-2.5 -translate-y-1/2 text-faint" aria-hidden />
              <input value={wanted} onChange={(event) => setWanted(event.target.value)} placeholder="Filter" aria-label="Filter programs" className={cx(INPUT, 'h-8 pl-8')} />
            </label>
          }
        >
          {processes.state === 'loading' ? <Loading what="Reading programs" /> : (
            <table className="w-full text-sm">
              <thead><tr className="text-left text-[13px] text-faint"><th className="pb-2 font-normal">Name</th><th className="pb-2 text-right font-normal">Processor</th><th className="pb-2 text-right font-normal">Memory</th><th className="w-10"><span className="sr-only">Close</span></th></tr></thead>
              <tbody>
                {rows.map((process) => (
                  <tr key={process.name} className="group border-t border-line">
                    <td className="max-w-0 truncate py-1.5 pr-3">{process.name}{process.count > 1 && <span className="ml-2 text-[13px] text-faint">{process.count} processes</span>}</td>
                    <td className={cx('num w-24 py-1.5 text-right', process.cpu > 50 && 'text-amber')}>{process.cpu.toFixed(1)}%</td>
                    <td className="num w-24 py-1.5 text-right">{bytes(process.memory_bytes)}</td>
                    <td className="py-0.5 text-right"><IconButton icon={X} size={14} label={`Close ${process.name}`} className="ml-auto size-7 opacity-0 group-hover:opacity-100 focus-visible:opacity-100" onClick={() => close(process.name)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {processes.state === 'ready' && rows.length === 0 && <p className="py-6 text-center text-sm text-soft">No program has “{wanted}” in its name.</p>}
        </Card>
        <Card title="Listening ports">
          {ports.state === 'loading' ? <Loading what="Reading ports" /> : ports.state === 'failed' ? <p className="text-sm text-soft">{ports.message}</p> : ports.data.length === 0 ? <p className="text-sm text-soft">Nothing listens on this computer.</p> : (
            <ul>
              {ports.data.map((port) => (
                <li key={`${port.port}${port.address}`} className="flex items-baseline gap-3 border-t border-line py-2 text-sm first:border-0 first:pt-0">
                  <span className="num w-14 text-cyan">{port.port}</span>
                  <span className="min-w-0 flex-1 truncate">{port.started_by_nexus ?? port.process ?? <span className="text-faint">Another user’s program</span>}</span>
                  <span className="text-[13px] text-faint">{port.address === '127.0.0.1' || port.address === '::1' ? 'This computer' : 'Network'}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </Screen>
  )
}
