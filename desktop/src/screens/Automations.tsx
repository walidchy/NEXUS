import '@xyflow/react/dist/style.css'
import { Background, type Connection, Controls, type Edge, Handle, type Node, type NodeProps, Position, ReactFlow, ReactFlowProvider } from '@xyflow/react'
import { AnimatePresence, motion } from 'motion/react'
import { ArrowLeft, BellRing, CalendarClock, FilePlus2, Gauge, GitFork, Hand, Newspaper, Play, Plus, Save, Terminal, Trash2, Zap } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Button, cx, Empty, Failure, Heading, IconButton, INPUT, Loading, RiskTag, Screen, Switch } from '@/components/ui'
import { api } from '@/lib/api'
import { plural, took, when } from '@/lib/format'
import { MOVE, QUICK } from '@/lib/motion'
import type { Automation, AutomationRun, NodeKind, Review, Starter, Workflow, WorkflowNode } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, change, open, toast, useStore } from '@/state/store'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const KINDS: Record<NodeKind, { name: string; icon: typeof Zap; add: string }> = {
  trigger: { name: 'Starts when', icon: Zap, add: 'Another start' },
  command: { name: 'Do', icon: Terminal, add: 'An order' },
  condition: { name: 'Only if', icon: GitFork, add: 'A condition' },
  briefing: { name: 'Tell me', icon: Newspaper, add: 'A briefing' },
  notify: { name: 'Notify', icon: BellRing, add: 'A notification' },
}
const STARTERS = { manual: Hand, schedule: CalendarClock, threshold: Gauge, file_change: FilePlus2, event: Zap } as const

function sayStarter(starter: Starter): string {
  switch (starter.kind) {
    case 'manual': return 'You press Run'
    case 'schedule': {
      if (starter.every_minutes) return `Every ${starter.every_minutes} min`
      const days = starter.days ?? [0, 1, 2, 3, 4, 5, 6]
      const name = days.length === 7 ? 'Every day' : days.join() === '0,1,2,3,4' ? 'Weekdays' : days.map((day) => DAYS[day]).join(', ')
      return `${name} at ${(starter.at ?? []).join(', ')}`
    }
    case 'threshold': return `${starter.metric === 'cpu' ? 'Processor' : starter.metric} ${starter.above === false ? 'under' : 'over'} ${starter.value}%`
    case 'file_change': return `A file changes in ${starter.folder.split(/[\\/]/).at(-1) ?? ''}`
    case 'event': return { program_stopped: 'A program stops', plan_failed: 'A plan fails', nexus_started: 'NEXUS starts' }[starter.event]
  }
}

function sayNode({ kind, config }: Pick<WorkflowNode, 'kind' | 'config'>): string {
  switch (kind) {
    case 'trigger': return sayStarter(config['starts'] as Starter)
    case 'command': return (config['command'] as string) || 'Write an order'
    case 'condition': return `${String(config['reading'])} ${config['above'] === false ? 'under' : 'over'} ${String(config['value'])}%`
    case 'briefing': return 'What happened, and what is next'
    case 'notify': return (config['text'] as string) || 'Write a message'
  }
}

type FlowNode = Node<{ node: WorkflowNode; state?: string }, 'step'>

function StepNode({ data, selected }: NodeProps<FlowNode>) {
  const { node, state } = data
  const { name, icon } = KINDS[node.kind]
  const Icon = node.kind === 'trigger' ? STARTERS[(node.config['starts'] as Starter).kind] : icon
  const tone = state === 'running' ? 'border-cyan' : state === 'failed' ? 'border-red' : state === 'done' || state === 'completed' ? 'border-cyan/50' : selected ? 'border-ink' : 'border-line-strong'
  return (
    <div className={cx('w-56 rounded-card border bg-slab px-3.5 py-3 transition-colors', tone)}>
      {node.kind !== 'trigger' && <Handle type="target" position={Position.Left} className="!size-2.5 !border-2 !border-void !bg-soft" />}
      <p className="flex items-center gap-2 text-note text-soft"><Icon size={14} className={node.kind === 'trigger' ? 'text-cyan' : ''} aria-hidden />{name}</p>
      <p className="mt-1 text-body leading-snug break-words">{sayNode(node)}</p>
      {node.kind === 'condition' ? (
        <>
          <Handle id="yes" type="source" position={Position.Right} style={{ top: '34%' }} className="!size-2.5 !border-2 !border-void !bg-cyan" />
          <span className="pointer-events-none absolute top-[34%] -right-7 -translate-y-1/2 text-micro text-cyan">yes</span>
          <Handle id="no" type="source" position={Position.Right} style={{ top: '74%' }} className="!size-2.5 !border-2 !border-void !bg-soft" />
          <span className="pointer-events-none absolute top-[74%] -right-6 -translate-y-1/2 text-micro text-faint">no</span>
        </>
      ) : <Handle type="source" position={Position.Right} className="!size-2.5 !border-2 !border-void !bg-soft" />}
    </div>
  )
}
const nodeTypes = { step: StepNode }

const toFlow = (nodes: WorkflowNode[]): FlowNode[] => nodes.map((node) => ({ id: node.key, type: 'step', position: { x: node.x, y: node.y }, data: { node } }))
const toEdges = (nodes: WorkflowNode[]): Edge[] =>
  nodes.flatMap((node) => node.after.map((link) => {
    const [source = '', branch] = link.split(':')
    return { id: `${link}>${node.key}`, source, target: node.key, ...(branch ? { sourceHandle: branch } : {}) }
  }))

const FRESH: Record<NodeKind, Record<string, unknown>> = {
  trigger: { starts: { kind: 'manual' } },
  command: { command: '' },
  condition: { reading: 'memory', above: true, value: 80 },
  briefing: { language: 'en' },
  notify: { text: '' },
}

function StarterFields({ starter, onChange }: { starter: Starter; onChange: (starter: Starter) => void }) {
  const kinds: { value: Starter['kind']; label: string; fresh: Starter }[] = [
    { value: 'manual', label: 'You press Run', fresh: { kind: 'manual' } },
    { value: 'schedule', label: 'At a time', fresh: { kind: 'schedule', days: [0, 1, 2, 3, 4], at: ['09:00'] } },
    { value: 'threshold', label: 'The computer passes a limit', fresh: { kind: 'threshold', metric: 'memory', above: true, value: 90, hold_seconds: 60 } },
    { value: 'file_change', label: 'A file changes', fresh: { kind: 'file_change', folder: '', pattern: '*' } },
    { value: 'event', label: 'Something happens in NEXUS', fresh: { kind: 'event', event: 'program_stopped' } },
  ]
  return (
    <div className="grid gap-3">
      <label className="block text-note text-soft">What starts it
        <select value={starter.kind} onChange={(event) => onChange(kinds.find((kind) => kind.value === event.target.value)?.fresh ?? starter)} className={cx(INPUT, 'mt-1.5')}>
          {kinds.map((kind) => <option key={kind.value} value={kind.value}>{kind.label}</option>)}
        </select>
      </label>
      {starter.kind === 'schedule' && (
        <>
          <div role="group" aria-label="Days" className="flex gap-1">
            {DAYS.map((name, day) => {
              const days = starter.days ?? []
              const on = days.includes(day)
              return <button key={name} type="button" aria-pressed={on} onClick={() => onChange({ ...starter, days: on ? days.filter((other) => other !== day) : [...days, day].sort() })} className={cx('press h-8 flex-1 rounded-control border text-meta', on ? 'chosen text-ink' : 'border-line-strong text-soft hover:border-faint hover:text-ink')}>{name}</button>
            })}
          </div>
          <label className="block text-note text-soft">Time
            <input type="time" value={starter.at?.[0] ?? '09:00'} onChange={(event) => onChange({ ...starter, at: [event.target.value || '09:00'] })} className={cx(INPUT, 'mt-1.5')} />
          </label>
        </>
      )}
      {starter.kind === 'threshold' && <Limit reading={starter.metric} above={starter.above ?? true} value={starter.value} onChange={(metric, above, value) => onChange({ ...starter, metric, above, value })} />}
      {starter.kind === 'file_change' && (
        <>
          <label className="block text-note text-soft">Folder<input value={starter.folder} onChange={(event) => onChange({ ...starter, folder: event.target.value })} className={cx(INPUT, 'mt-1.5')} spellCheck={false} /></label>
          <label className="block text-note text-soft">Files<input value={starter.pattern ?? '*'} onChange={(event) => onChange({ ...starter, pattern: event.target.value })} placeholder="*.pdf" className={cx(INPUT, 'mt-1.5')} spellCheck={false} /></label>
        </>
      )}
      {starter.kind === 'event' && (
        <label className="block text-note text-soft">Event
          <select value={starter.event} onChange={(event) => onChange({ ...starter, event: event.target.value as typeof starter.event })} className={cx(INPUT, 'mt-1.5')}>
            <option value="program_stopped">A program NEXUS started stops by itself</option>
            <option value="plan_failed">A plan does not finish</option>
            <option value="nexus_started">NEXUS starts</option>
          </select>
        </label>
      )}
    </div>
  )
}

type Measured = 'cpu' | 'memory' | 'disk' | 'battery'
function Limit({ reading, above, value, onChange }: { reading: Measured; above: boolean; value: number; onChange: (reading: Measured, above: boolean, value: number) => void }) {
  return (
    <div className="grid grid-cols-[1fr_1fr_80px] gap-2">
      <select aria-label="Reading" value={reading} onChange={(event) => onChange(event.target.value as Measured, above, value)} className={INPUT}><option value="cpu">Processor</option><option value="memory">Memory</option><option value="disk">Disk</option><option value="battery">Battery</option></select>
      <select aria-label="Direction" value={above ? 'over' : 'under'} onChange={(event) => onChange(reading, event.target.value === 'over', value)} className={INPUT}><option value="over">over</option><option value="under">under</option></select>
      <input aria-label="Percent" type="number" min={1} max={99} value={value} onChange={(event) => onChange(reading, above, Number(event.target.value))} className={cx(INPUT, 'num')} />
    </div>
  )
}

function Fields({ node, onChange }: { node: WorkflowNode; onChange: (config: Record<string, unknown>) => void }) {
  const { config } = node
  switch (node.kind) {
    case 'trigger': return <StarterFields starter={config['starts'] as Starter} onChange={(starts) => onChange({ starts })} />
    case 'command':
      return (
        <div className="grid gap-3">
          <label className="block text-note text-soft">Order, in your own words
            <textarea value={config['command'] as string} onChange={(event) => onChange({ ...config, command: event.target.value })} rows={3} maxLength={500} placeholder="prepare Sentinel AI" className={cx(INPUT, 'mt-1.5 h-auto resize-none py-2')} />
          </label>
          <label className="block text-note text-soft">If it fails
            <select value={(config['on_failure'] as string | undefined) ?? 'stop'} onChange={(event) => onChange({ ...config, on_failure: event.target.value })} className={cx(INPUT, 'mt-1.5')}><option value="stop">Stop here</option><option value="continue">Go on with the rest</option></select>
          </label>
          <label className="block text-note text-soft">Try again
            <select value={(config['retries'] as number | undefined) ?? 0} onChange={(event) => onChange({ ...config, retries: Number(event.target.value) })} className={cx(INPUT, 'mt-1.5')}>{[0, 1, 2, 3].map((count) => <option key={count} value={count}>{count === 0 ? 'Never' : count === 1 ? 'Once' : `${count} times`}</option>)}</select>
          </label>
        </div>
      )
    case 'condition': return <Limit reading={config['reading'] as Measured} above={config['above'] !== false} value={config['value'] as number} onChange={(reading, above, value) => onChange({ reading, above, value })} />
    case 'briefing':
      return (
        <label className="block text-note text-soft">Language
          <select value={(config['language'] as string | undefined) ?? 'en'} onChange={(event) => onChange({ language: event.target.value })} className={cx(INPUT, 'mt-1.5')}><option value="en">English</option><option value="fr">Français</option><option value="ary">Darija</option></select>
        </label>
      )
    case 'notify': return <label className="block text-note text-soft">Message<input value={config['text'] as string} onChange={(event) => onChange({ text: event.target.value })} maxLength={300} className={cx(INPUT, 'mt-1.5')} /></label>
  }
}

function Approve({ review, onApprove, onClose }: { review: Review; onApprove: () => void; onClose: () => void }) {
  useEffect(() => {
    const press = (event: KeyboardEvent): void => { if (event.key === 'Escape') onClose() }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [onClose])
  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={QUICK} className="absolute inset-0 z-30 grid place-items-center bg-void/80 p-6" onClick={onClose}>
      <motion.div role="dialog" aria-modal aria-labelledby="review" initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }} transition={MOVE} onClick={(event) => event.stopPropagation()} className="w-full max-w-lg rounded-card border border-line-strong bg-slab p-6 shadow-float">
        <h2 id="review" className="wide text-title font-medium">What it will do without asking</h2>
        <p className="mt-2 text-body text-pretty text-soft">You allow exactly these steps. If one of them changes, the automation stops and asks you again.</p>
        <ul className="quiet-scroll mt-5 max-h-72">
          {review.steps.map((step, index) => (
            <li key={index} className="flex items-center justify-between gap-4 border-t border-line py-3 text-body first:border-0"><span className="min-w-0"><span className="block truncate font-medium">{step.title}</span><span className="block truncate text-note text-soft">{step.scope}</span></span><RiskTag risk={step.risk} /></li>
          ))}
          {!review.steps.length && <li className="text-body text-soft">It only reads and tells you things.</li>}
        </ul>
        {review.problems.map((problem) => <p key={problem} className="mt-3 rounded-control border border-red/40 bg-red/10 px-3 py-2 text-body text-red">{problem}</p>)}
        <div className="mt-6 flex justify-end gap-2"><Button tone="ghost" onClick={onClose}>Not now</Button><Button tone="main" autoFocus disabled={review.problems.length > 0} onClick={onApprove}>Turn it on</Button></div>
      </motion.div>
    </motion.div>
  )
}

function Editor({ start, id, onSaved }: { start: Workflow; id: string | null; onSaved: () => void }) {
  const [name, setName] = useState(start.name)
  const [nodes, setNodes] = useState<FlowNode[]>(() => toFlow(start.nodes))
  const [edges, setEdges] = useState<Edge[]>(() => toEdges(start.nodes))
  const [dirty, setDirty] = useState(id === null)
  const [review, setReview] = useState<Review | null>(null)
  const version = useStore((state) => state.changes.automations)
  const [saved] = useLoad(() => (id ? api.get<Automation[]>('/automations').then((all) => all.find((item) => item.id === id) ?? null) : Promise.resolve(null)), `automation ${id ?? ''}`, version)
  const [runs] = useLoad(() => (id ? api.get<AutomationRun[]>(`/automations/${id}/runs`) : Promise.resolve([])), `runs ${id ?? ''}`, version)
  const current = saved.state === 'ready' ? saved.data : null
  const chosen = nodes.find((node) => node.selected)
  const last = runs.state === 'ready' ? runs.data[0] : undefined

  const shown = useMemo(() => nodes.map((node) => ({ ...node, data: { ...node.data, ...(last?.nodes[node.id] ? { state: last.nodes[node.id]!.state } : {}) } })), [nodes, last])
  const connect = useCallback(({ source, target, sourceHandle }: Connection) => {
    setEdges((before) => [...before.filter((edge) => !(edge.source === source && edge.target === target)), { id: `${source}:${sourceHandle ?? ''}>${target}`, source, target, ...(sourceHandle ? { sourceHandle } : {}) }])
    setDirty(true)
  }, [])
  const add = (kind: NodeKind): void => {
    const number = Math.max(0, ...nodes.map((node) => Number(/\d+$/.exec(node.id)?.[0] ?? 0))) + 1
    const key = `${kind}${number}`
    const after = nodes.find((node) => node.selected) ?? nodes.at(-1)
    const node: WorkflowNode = { key, kind, label: '', config: FRESH[kind], after: [], x: (after?.position.x ?? 0) + (kind === 'trigger' ? 0 : 290), y: (after?.position.y ?? 0) + (kind === 'trigger' ? 130 : 0) }
    setNodes((before) => [...before.map((other) => ({ ...other, selected: false })), { ...toFlow([node])[0]!, selected: true }])
    if (kind !== 'trigger' && after) setEdges((before) => [...before, { id: `${after.id}>${key}`, source: after.id, target: key, ...(after.data.node.kind === 'condition' ? { sourceHandle: 'yes' } : {}) }])
    setDirty(true)
  }
  const configure = (config: Record<string, unknown>): void => {
    if (!chosen) return
    setNodes((before) => before.map((node) => (node.id === chosen.id ? { ...node, data: { ...node.data, node: { ...node.data.node, config } } } : node)))
    setDirty(true)
  }
  const store = async (): Promise<string | null> => {
    const body: Workflow = {
      name: name.trim() || 'Automation',
      summary: start.summary,
      nodes: nodes.map(({ id: key, position, data }) => ({
        ...data.node,
        x: Math.round(position.x),
        y: Math.round(position.y),
        after: edges.filter((edge) => edge.target === key).map((edge) => (edge.sourceHandle ? `${edge.source}:${edge.sourceHandle}` : edge.source)),
      })),
    }
    const done = await attempt(id ? api.put<Automation>(`/automations/${id}`, body) : api.post<Automation>('/automations', body))
    if (!done) return null
    setDirty(false)
    onSaved()
    return done.id
  }
  const turnOn = async (): Promise<void> => {
    const key = dirty ? await store() : id
    if (!key) return
    if (!id) open('automations', key)
    setReview((await attempt(api.get<Review>(`/automations/${key}/review`))) ?? null)
  }
  const approve = async (): Promise<void> => {
    if (!review || !id) return
    if (await attempt(api.post(`/automations/${id}/enable`, { approved: review.steps.map((step) => step.fingerprint) }))) toast('It is on.')
    setReview(null)
  }

  return (
    <section className="relative flex h-full min-w-0 flex-1 flex-col" aria-label="Automation editor">
      <header className="flex flex-wrap items-center gap-3 border-b border-line px-edge py-3.5">
        <IconButton icon={ArrowLeft} label="All automations" onClick={() => open('automations')} className="-ml-2" />
        <input value={name} onChange={(event) => { setName(event.target.value); setDirty(true) }} aria-label="Name" maxLength={120} className="wide h-10 min-w-0 flex-1 rounded-control bg-transparent px-2 text-title font-medium transition-colors hover:bg-graphite focus-visible:bg-graphite select-text" />
        {current && <span className="text-note text-soft">{current.enabled ? (current.next_run ? `Next: ${when(current.next_run)}` : 'On') : 'Off'}</span>}
        {id && <Button icon={Play} disabled={dirty || current?.running} onClick={() => void attempt(api.post(`/automations/${id}/run`)).then((run) => run && toast('Running.'))}>Run now</Button>}
        <Button icon={Save} disabled={!dirty} onClick={() => void store().then((key) => key && !id && open('automations', key))}>Save</Button>
        {current?.enabled ? <Button onClick={() => void attempt(api.post(`/automations/${current.id}/disable`))}>Turn off</Button> : <Button tone="main" onClick={() => void turnOn()}>Review and turn on</Button>}
      </header>
      <div className="flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1">
          <ReactFlowProvider>
            <ReactFlow
              nodes={shown}
              edges={edges}
              nodeTypes={nodeTypes}
              forceColorMode="dark"
              onNodesChange={(changes) => setNodes((before) => changes.applyTo(before))}
              onEdgesChange={(changes) => setEdges((before) => changes.applyTo(before))}
              onNodeDragStop={() => setDirty(true)}
              onDelete={() => setDirty(true)}
              onConnect={connect}
              fitView
              fitViewOptions={{ maxZoom: 1, padding: 0.25 }}
              minZoom={0.4}
              defaultEdgeOptions={{ type: 'smoothstep', style: { stroke: 'var(--color-line-strong)', strokeWidth: 1.5 } }}
              proOptions={{ hideAttribution: true }}
              style={{ background: 'var(--color-void)' }}
            >
              <Background color="var(--color-line)" bgColor="var(--color-void)" gap={26} size={1.4} />
              <Controls showInteractive={false} className="!bottom-4 !left-4 overflow-hidden !rounded-row !border !border-line !shadow-none" />
            </ReactFlow>
          </ReactFlowProvider>
        </div>
        <aside className="quiet-scroll w-80 shrink-0 border-l border-line bg-graphite p-5">
          {chosen ? (
            <>
              <div className="mb-3 flex items-center justify-between"><h2 className="wide text-heading font-semibold">{KINDS[chosen.data.node.kind].name}</h2><IconButton icon={Trash2} size={15} label="Remove this part" onClick={() => { setNodes((before) => before.filter((node) => node.id !== chosen.id)); setEdges((before) => before.filter((edge) => edge.source !== chosen.id && edge.target !== chosen.id)); setDirty(true) }} /></div>
              <Fields key={chosen.id} node={chosen.data.node} onChange={configure} />
            </>
          ) : <p className="text-body text-pretty text-soft">Select a part to change it, or drag from one dot to another to connect them.</p>}
          <div className="mt-6 border-t border-line pt-4">
            <h2 className="wide mb-2 text-heading font-semibold">Add</h2>
            <div className="grid gap-1">{(Object.keys(KINDS) as NodeKind[]).map((kind) => { const { icon: Icon, add: label } = KINDS[kind]; return <button key={kind} type="button" onClick={() => add(kind)} className="press -mx-2 flex h-10 items-center gap-3 rounded-control px-2 text-body text-soft hover:bg-raised hover:text-ink"><Icon size={15} aria-hidden />{label}</button> })}</div>
          </div>
          {runs.state === 'ready' && runs.data.length > 0 && (
            <div className="mt-6 border-t border-line pt-4">
              <h2 className="wide mb-2 text-heading font-semibold">Last runs</h2>
              <ul className="grid gap-2">{runs.data.slice(0, 8).map((run) => <li key={run.id} className="text-note"><span className={cx('mr-2 inline-block size-1.5 rounded-full align-middle', run.state === 'completed' ? 'bg-cyan' : run.state === 'running' ? 'bg-blue' : 'bg-red')} aria-hidden />{when(run.started_at)}<span className="text-faint">, {run.state === 'completed' ? 'done' : run.state}{run.finished_at && ` in ${took(run.started_at, run.finished_at)}`}</span>{run.error && <span className="block text-red">{run.error}</span>}</li>)}</ul>
            </div>
          )}
        </aside>
      </div>
      <AnimatePresence>{review && <Approve review={review} onApprove={() => void approve()} onClose={() => setReview(null)} />}</AnimatePresence>
    </section>
  )
}

const IDEAS: { name: string; about: string; workflow: Workflow }[] = [
  {
    name: 'Morning briefing', about: 'Weekdays at 9: your computer, your projects and your reminders.',
    workflow: { name: 'Morning briefing', summary: '', nodes: [
      { key: 'start', kind: 'trigger', label: '', config: { starts: { kind: 'schedule', days: [0, 1, 2, 3, 4], at: ['09:00'] } }, after: [], x: 0, y: 0 },
      { key: 'brief', kind: 'briefing', label: '', config: { language: 'en' }, after: ['start'], x: 300, y: 0 },
    ] },
  },
  {
    name: 'Memory guard', about: 'Tells you when memory stays over 90% for a minute.',
    workflow: { name: 'Memory guard', summary: '', nodes: [
      { key: 'start', kind: 'trigger', label: '', config: { starts: { kind: 'threshold', metric: 'memory', above: true, value: 90, hold_seconds: 60 } }, after: [], x: 0, y: 0 },
      { key: 'look', kind: 'command', label: '', config: { command: 'why is my computer slow?' }, after: ['start'], x: 300, y: 0 },
    ] },
  },
  {
    name: 'Crash watch', about: 'When a program you started stops by itself, NEXUS explains the error.',
    workflow: { name: 'Crash watch', summary: '', nodes: [
      { key: 'start', kind: 'trigger', label: '', config: { starts: { kind: 'event', event: 'program_stopped' } }, after: [], x: 0, y: 0 },
      { key: 'explain', kind: 'command', label: '', config: { command: 'explain the last error' }, after: ['start'], x: 300, y: 0 },
    ] },
  },
]

export default function Automations() {
  const { detail, changes, settings, messages } = useStore((state) => state)
  const [found, reload] = useLoad(() => api.get<Automation[]>('/automations'), 'automations', changes.automations)
  const [draft, setDraft] = useState<Workflow | null>(null)
  if (found.state === 'loading') return <Screen title="Automations"><Loading what="Reading your automations" /></Screen>
  if (found.state === 'failed') return <Screen title="Automations"><Failure message={found.message} retry={reload} /></Screen>

  if (detail === 'new') {
    const offered = messages.findLast((message) => message.data.automation)?.data.automation
    const start = draft ?? {
      name: offered?.name ?? 'New automation', summary: '',
      nodes: [
        { key: 'start', kind: 'trigger' as const, label: '', config: { starts: offered?.trigger ?? { kind: 'manual' } }, after: [], x: 0, y: 0 },
        { key: 'command1', kind: 'command' as const, label: '', config: { command: offered?.command ?? '' }, after: ['start'], x: 300, y: 0 },
      ],
    }
    return <Editor key="new" start={start} id={null} onSaved={reload} />
  }
  const chosen = found.data.find((automation) => automation.id === detail)
  if (chosen) return <Editor key={chosen.id} start={chosen} id={chosen.id} onSaved={reload} />

  const begin = (workflow: Workflow | null): void => {
    setDraft(workflow)
    open('automations', 'new')
  }
  const paused = settings?.automations_paused ?? false
  const on = found.data.filter((automation) => automation.enabled).length
  const lead = found.data.length
    ? `${plural(found.data.length, 'automation')}, ${paused ? 'all paused' : `${on} on`}. They run only after you have seen and allowed every step.`
    : 'They run only after you have seen and allowed every step.'
  return (
    <Screen title="Automations" lead={lead} actions={<Button tone="main" icon={Plus} onClick={() => begin(null)}>New automation</Button>}>
      <div className="max-w-3xl">
        {found.data.length > 0 ? (
          <>
            <div className="border-b border-line"><Switch on={!paused} label={paused ? 'All automations are paused' : 'Automations may run'} detail="One switch for all of them. While it is off, none of them starts." onChange={(may) => void change({ automations_paused: !may })} /></div>
            <ul>
              {found.data.map((automation) => (
                <li key={automation.id} className="flex items-center gap-4 border-b border-line py-3.5">
                  <span className={cx('size-2 shrink-0 rounded-full', automation.running ? 'animate-pulse bg-cyan' : automation.enabled && !paused ? 'bg-cyan' : 'bg-line-strong')} aria-hidden />
                  <button type="button" onClick={() => open('automations', automation.id)} className="group min-w-0 flex-1 rounded-control text-left">
                    <span className="block truncate text-body font-medium transition-colors group-hover:text-cyan">{automation.name}</span>
                    <span className="mt-0.5 block truncate text-note text-soft">{automation.when.join(', ')}{automation.next_run && automation.enabled && !paused ? `. Next ${when(automation.next_run)}` : ''}</span>
                  </button>
                  <span className={cx('text-note', automation.enabled && !paused ? 'text-cyan' : 'text-soft')}>{automation.running ? 'Running' : automation.enabled ? (paused ? 'Paused' : 'On') : 'Off'}</span>
                  <IconButton icon={Trash2} size={15} label={`Delete ${automation.name}`} onClick={() => void attempt(api.remove(`/automations/${automation.id}`)).then(() => { reload(); toast('Deleted.', 'plain', () => void attempt(api.post('/automations', { name: automation.name, summary: automation.summary, nodes: automation.nodes })).then(reload)) })} />
                </li>
              ))}
            </ul>
          </>
        ) : (
          <Empty title="Nothing runs by itself yet">Say “every weekday at 9, prepare Sentinel AI” and NEXUS draws the automation, then shows it to you before anything runs. Or start from one of the three below and change it.</Empty>
        )}
        <Heading className="mt-10 mb-1">{found.data.length ? 'Start another from one of these' : 'Start from one of these'}</Heading>
        <ul>
          {IDEAS.map((idea) => (
            <li key={idea.name} className="flex items-center gap-5 border-b border-line py-3.5">
              <div className="min-w-0 flex-1">
                <p className="text-body font-medium">{idea.name}</p>
                <p className="mt-0.5 text-note text-soft">{idea.about}</p>
              </div>
              <Button small onClick={() => begin(idea.workflow)}>Use this</Button>
            </li>
          ))}
        </ul>
      </div>
    </Screen>
  )
}
