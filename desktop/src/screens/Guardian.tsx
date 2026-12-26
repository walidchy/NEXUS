import { CheckCircle2, Download, OctagonX, ShieldAlert, ShieldCheck, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Button, Card, Choices, cx, Empty, Failure, IconButton, Loading, RISKS, Screen, Switch } from '@/components/ui'
import { api, save } from '@/lib/api'
import { plural, when } from '@/lib/format'
import type { AuditCheck, AuditEntry, Guardian as Guards, Risk } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, stopEverything, toast, useStore } from '@/state/store'

const KINDS: Record<string, string> = {
  'plan.created': 'Plan made', 'plan.cancelled': 'Plan cancelled', 'permission.granted': 'You allowed', 'permission.refused': 'You refused',
  'permission.revoked': 'Permission removed', 'step.started': 'Started', 'step.done': 'Verified', 'step.already': 'Already so', 'step.failed': 'Failed',
  'step.denied': 'Blocked by a rule', 'step.refused': 'Refused', 'step.blocked': 'Not started', 'step.cancelled': 'Cancelled', 'step.undone': 'Undone',
  'projects.scanned': 'Looked for projects', 'tool.enabled': 'Tool turned on', 'tool.disabled': 'Tool turned off', 'settings.microphone': 'Microphone',
  'settings.vision': 'Screen reading', 'settings.desktop_control': 'Desktop control', 'settings.automations_paused': 'Automations paused',
}

function told(body: Record<string, unknown>): string {
  for (const key of ['request', 'scope', 'summary', 'error', 'tool', 'folder', 'reason'] as const) if (typeof body[key] === 'string' && body[key]) return body[key]
  if (typeof body['enabled'] === 'boolean') return body['enabled'] ? 'Turned on' : 'Turned off'
  return ''
}

function Permissions({ guards, reload }: { guards: Guards; reload: () => void }) {
  const names = new Map(guards.tools.map((tool) => [tool.name, tool]))
  if (!guards.permissions.length) return <Empty title="No standing permission">Every step that starts, changes or closes something asks first. Choose “For an hour” or “Always” on a step and it will be listed here.</Empty>
  return (
    <Card title={plural(guards.permissions.length, 'standing permission')} aside={<Button small tone="bad" onClick={() => void attempt(api.remove('/guardian/permissions')).then(reload)}>Remove all</Button>}>
      <ul>
        {guards.permissions.map((permission) => (
          <li key={permission.id} className="flex items-center gap-4 border-t border-line py-3 first:border-0 first:pt-1">
            <div className="min-w-0 flex-1">
              <p className="truncate text-body font-medium">{permission.label}</p>
              <p className="mt-0.5 text-note text-soft">{names.get(permission.tool)?.summary}</p>
            </div>
            <span className={cx('text-note', permission.expires_at ? 'text-soft' : 'text-amber')}>{permission.expires_at ? `Until ${when(permission.expires_at)}` : 'Always'}</span>
            <span className="num w-20 text-right text-faint">{plural(permission.uses, 'use')}</span>
            <IconButton icon={Trash2} size={15} label={`Remove the permission for ${permission.label}`} onClick={() => void attempt(api.remove(`/guardian/permissions/${permission.id}`)).then(reload)} />
          </li>
        ))}
      </ul>
    </Card>
  )
}

function Tools({ guards, reload }: { guards: Guards; reload: () => void }) {
  const order: Risk[] = ['read_only', 'low', 'sensitive', 'destructive']
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      {order.map((risk) => {
        const tools = guards.tools.filter((tool) => tool.risk === risk)
        return (
          <Card key={risk} title={<span className="flex items-center gap-2.5"><span className={cx('size-2 rounded-full', RISKS[risk].dot)} aria-hidden />{RISKS[risk].label}</span>} aside={<span className="text-note text-soft">{risk === 'read_only' ? 'Never asks' : risk === 'destructive' ? 'Asks every time' : 'Asks first'}</span>} className={cx(risk === 'destructive' && 'border-red/30')}>
            <div className="divide-y divide-line">
              {tools.map((tool) => (
                <Switch key={tool.name} on={tool.enabled} label={tool.summary} detail={<span className="num text-faint">{tool.name}</span>} onChange={(enabled) => void attempt(api.put(`/guardian/tools/${tool.name}`, { enabled })).then(reload)} />
              ))}
            </div>
          </Card>
        )
      })}
    </div>
  )
}

function Audit() {
  const version = useStore((state) => state.changes.timeline)
  const [found, reload] = useLoad(() => api.get<AuditEntry[]>('/audit?limit=200'), 'audit', version)
  const [check, setCheck] = useState<AuditCheck | null>(null)
  const verify = async (): Promise<void> => {
    const result = await attempt(api.get<AuditCheck>('/audit/verify'))
    if (!result) return
    setCheck(result)
    toast(result.intact ? 'The log is complete and unchanged.' : 'The log was changed.', result.intact ? 'plain' : 'bad')
  }
  if (found.state === 'loading') return <Loading what="Reading the log" />
  if (found.state === 'failed') return <Failure message={found.message} retry={reload} />
  return (
    <>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <p className="flex items-center gap-2.5 text-body text-soft">
          {check ? (check.intact ? <CheckCircle2 size={16} className="text-cyan" aria-hidden /> : <ShieldAlert size={16} className="text-red" aria-hidden />) : <ShieldCheck size={16} aria-hidden />}
          {check ? (check.intact ? `All ${check.entries} entries follow each other, nothing was changed.` : `Entry ${check.broken_at ?? '?'} does not fit: ${check.reason ?? ''}`) : 'Each entry seals the one before it, so a change anywhere shows.'}
        </p>
        <div className="flex gap-2">
          <Button small onClick={() => void verify()}>Check the seal</Button>
          <Button small icon={Download} onClick={() => void attempt(save('/audit/export', 'nexus-audit.jsonl'))}>Export</Button>
        </div>
      </div>
      <table className="w-full text-body">
        <thead><tr className="text-left text-note text-soft"><th className="pb-2 font-normal">Number</th><th className="pb-2 font-normal">When</th><th className="pb-2 font-normal">What</th><th className="pb-2 font-normal">Detail</th><th className="pb-2 text-right font-normal">Seal</th></tr></thead>
        <tbody>
          {found.data.map((entry) => (
            <tr key={entry.seq} className="border-t border-line transition-colors hover:bg-raised/40">
              <td className="num w-16 py-2 text-faint">{entry.seq}</td>
              <td className="w-36 py-2 text-note text-soft">{when(entry.at)}</td>
              <td className={cx('w-48 py-2 font-medium', entry.kind.includes('failed') || entry.kind.includes('denied') ? 'text-red' : entry.kind.startsWith('permission') ? 'text-amber' : 'text-ink')}>{KINDS[entry.kind] ?? entry.kind}</td>
              <td className="selectable max-w-0 truncate py-2 text-soft" title={told(entry.body)}>{told(entry.body)}</td>
              <td className="num w-24 py-2 text-right text-faint" title={entry.digest}>{entry.digest.slice(0, 8)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

export default function Guardian() {
  const [tab, setTab] = useState<'permissions' | 'tools' | 'audit'>('permissions')
  const version = useStore((state) => state.changes.timeline)
  const [guards, reload] = useLoad(() => api.get<Guards>('/guardian'), 'guardian', version)
  return (
    <Screen
      title="Guardian"
      lead={`Every action passes here. ${RISKS.destructive.label}? Then it asks every single time, whatever you allowed before.`}
      actions={<Button tone="bad" icon={OctagonX} onClick={() => void stopEverything()}>Stop everything</Button>}
    >
      <Choices label="Show" value={tab} onChange={setTab} options={[{ value: 'permissions', label: 'Permissions' }, { value: 'tools', label: 'What it can do' }, { value: 'audit', label: 'Audit log' }]} />
      <div className="mt-6">
        {tab === 'audit' ? <Audit /> : guards.state === 'loading' ? <Loading what="Reading the rules" /> : guards.state === 'failed' ? <Failure message={guards.message} retry={reload} /> : tab === 'permissions' ? <Permissions guards={guards.data} reload={reload} /> : <Tools guards={guards.data} reload={reload} />}
      </div>
    </Screen>
  )
}
