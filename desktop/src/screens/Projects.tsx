import { AnimatePresence, motion } from 'motion/react'
import { FlaskConical, FolderOpen, FolderPlus, GitBranch, Play, RefreshCw, Rocket, Square, Trash2 } from 'lucide-react'
import { type SubmitEvent, useEffect, useRef, useState } from 'react'
import { Button, Card, cx, Empty, Failure, FIELD, IconButton, Loading, Screen } from '@/components/ui'
import { QUICK } from '@/lib/motion'
import { api, inTauri } from '@/lib/api'
import { place, plural, service, when } from '@/lib/format'
import { shell } from '@/lib/shell'
import type { Project, Run, Task } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, open, order, toast, useStore } from '@/state/store'

const say = (text: string): void => {
  open('center')
  void order(text)
}

function AddFolder({ onDone, first }: { onDone: () => void; first?: boolean }) {
  const [path, setPath] = useState('')
  const [busy, setBusy] = useState(false)
  const scan = async (folder: string): Promise<void> => {
    setBusy(true)
    const found = await attempt(api.post<Project[]>('/projects/scan', { path: folder }))
    setBusy(false)
    if (!found) return
    toast(found.length ? `${plural(found.length, 'project')} found.` : 'No project in this folder.')
    setPath('')
    onDone()
  }
  const submit = (event: SubmitEvent): void => {
    event.preventDefault()
    if (path.trim()) void scan(path.trim())
  }
  return (
    <form onSubmit={submit} className={cx('flex gap-2', first && 'w-full max-w-md')}>
      <input value={path} onChange={(event) => setPath(event.target.value)} aria-label="Folder to look in" placeholder={navigator.userAgent.includes('Windows') ? 'C:\\Users\\you\\code' : '~/code'} className={cx(FIELD, 'num', first ? 'flex-1' : 'w-56')} spellCheck={false} />
      {inTauri && <Button icon={FolderOpen} disabled={busy} onClick={() => void shell.pickFolder().then((folder) => (folder ? scan(folder) : undefined))}>Browse</Button>}
      <Button type="submit" tone={first ? 'main' : 'plain'} icon={FolderPlus} disabled={busy || !path.trim()}>{busy ? 'Looking' : 'Look for projects'}</Button>
    </form>
  )
}

const NAMES: Record<string, string> = { backend: 'Backend', frontend: 'Frontend', database: 'Database', tests: 'Tests', worker: 'Worker', docs: 'Docs' }

function Output({ run }: { run: Run }) {
  const live = useStore((state) => state.output[run.id])
  const [earlier, setEarlier] = useState<string[]>([])
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    void api.get<{ lines: string[] }>(`/runs/${run.id}/output`).then(({ lines }) => setEarlier(lines)).catch(() => undefined)
  }, [run.id])
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' })
  }, [live, earlier])
  const lines = [...earlier, ...(live ?? []).filter((line) => !earlier.includes(line))].slice(-200)
  return (
    <div className="quiet-scroll mt-3 max-h-64 rounded-row border border-line bg-void p-3.5" role="log" aria-label={`Output of ${run.label}`}>
      <pre className="font-mono text-micro leading-relaxed whitespace-pre-wrap text-soft">{lines.length ? lines.join('\n') : 'No output yet.'}</pre>
      <div ref={end} />
    </div>
  )
}

function TaskRow({ project, task }: { project: Project; task: Task }) {
  const run = useStore((state) => Object.values(state.runs).findLast((item) => item.project === project.id && item.role === task.role))
  const alive = run?.state === 'running'
  const [shown, setShown] = useState(false)
  const name = NAMES[task.role] ?? task.role
  const failed = run?.exit_code ? `with code ${run.exit_code}` : ''
  const state = alive ? 'Running' : task.role === 'tests' ? (!run ? 'Not run yet' : failed ? `Failed ${failed}` : 'Passed') : failed ? `Stopped ${failed}` : 'Not running'
  return (
    <li className="border-t border-line py-3 first:border-0 first:pt-1">
      <div className="flex items-center gap-3.5">
        <span className={cx('size-2 shrink-0 rounded-full', alive ? 'bg-cyan' : run?.exit_code ? 'bg-red' : 'bg-line-strong')} aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="text-body font-medium">{name}<span className={cx('ml-2.5 text-note font-normal', alive ? 'text-cyan' : 'text-soft')}>{state}</span></p>
          <p className="num mt-0.5 truncate text-faint" title={task.argv.join(' ')}>{task.argv.map((part) => part.split(/[\\/]/).at(-1)).join(' ')}</p>
        </div>
        {run && <Button small tone="ghost" onClick={() => setShown(!shown)} aria-expanded={shown}>{shown ? 'Hide output' : 'Output'}</Button>}
        {(run?.port ?? task.port) !== null && <span className={cx('num', alive ? 'text-cyan' : 'text-faint')}>:{run?.port ?? task.port}</span>}
        {task.role === 'tests' ? <IconButton icon={FlaskConical} label={`Run the tests of ${project.name}`} onClick={() => say(`run the tests of ${project.name}`)} />
          : alive ? <IconButton icon={Square} size={14} label={`Stop the ${task.role} of ${project.name}`} onClick={() => say(`stop the ${task.role} of ${project.name}`)} />
          : <IconButton icon={Play} label={`Start the ${task.role} of ${project.name}`} onClick={() => say(`start the ${task.role} of ${project.name}`)} />}
      </div>
      <AnimatePresence initial={false}>
        {shown && run && <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={QUICK} className="overflow-hidden"><Output run={run} /></motion.div>}
      </AnimatePresence>
    </li>
  )
}

function Detail({ project, onRemoved }: { project: Project; onRemoved: () => void }) {
  const remove = async (): Promise<void> => {
    await attempt(api.remove(`/projects/${project.id}`))
    toast(`${project.name} left the list. Its folder was not touched.`)
    onRemoved()
  }
  return (
    <div className="grid max-w-4xl grid-cols-1 gap-4">
      <div>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="wide text-title font-medium">{project.name}</h2>
            {project.summary && <p className="selectable mt-1.5 max-w-read text-body text-soft">{project.summary}</p>}
          </div>
          <div className="flex gap-2">
            <Button tone="main" icon={Rocket} onClick={() => say(`prepare ${project.name}`)}>Prepare</Button>
            <Button icon={FolderOpen} onClick={() => say(`open ${project.name}`)}>Open</Button>
          </div>
        </div>
        <p className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-1 text-note text-soft">
          <span className="num selectable text-ink" title={project.path}>{place(project.path)}</span>
          {project.git.branch && <span className="inline-flex items-center gap-1.5"><GitBranch size={13} aria-hidden />{project.git.branch}{project.git.changes > 0 && <span className="text-amber">{plural(project.git.changes, 'file')} not committed</span>}</span>}
          {project.git.last_commit && <span className="min-w-0 truncate">{project.git.last_commit}, {when(project.git.last_commit_at ?? '')}</span>}
        </p>
        <p className="mt-3 flex flex-wrap gap-1.5">{project.stack.map((name) => <span key={name} className="rounded-tag border border-line-strong px-2 py-0.5 text-note text-soft">{name}</span>)}</p>
      </div>
      <Card title="What it runs">
        {project.tasks.length ? <ul>{project.tasks.map((task) => <TaskRow key={task.role} project={project} task={task} />)}</ul> : <p className="text-body text-soft">NEXUS found no command it knows how to start in this project.</p>}
      </Card>
      {project.needs.length > 0 && (
        <Card title="What it needs">
          <ul>
            {project.needs.map((need) => (
              <li key={need.service} className="flex items-center gap-3.5 border-t border-line py-2.5 text-body first:border-0 first:pt-1">
                <span className="flex-1 font-medium">{service(need.service)}</span>
                <span className="text-note text-soft">from {need.source}</span>
                {need.port && <span className="num text-faint">:{need.port}</span>}
                <Button small onClick={() => say(`check ${service(need.service)}`)}>Check</Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <div><Button tone="ghost" small icon={Trash2} className="-ml-2" onClick={() => void remove()}>Remove from the list</Button></div>
    </div>
  )
}

export default function Projects() {
  const { detail, runs } = useStore((state) => state)
  const [found, reload] = useLoad(() => api.get<Project[]>('/projects'), 'projects')
  const roots = useStore((state) => state.settings?.project_roots ?? [])
  if (found.state === 'loading') return <Screen title="Projects"><Loading what="Reading your projects" /></Screen>
  if (found.state === 'failed') return <Screen title="Projects"><Failure message={found.message} retry={reload} /></Screen>
  const project = found.data.find((item) => item.id === detail) ?? found.data[0]
  const again = async (): Promise<void> => {
    for (const root of roots) await attempt(api.post('/projects/scan', { path: root }))
    reload()
  }
  const alive = new Set(Object.values(runs).filter((run) => run.state === 'running').map((run) => run.project)).size
  return (
    <Screen
      title="Projects"
      lead={found.data.length ? `${plural(found.data.length, 'project')}${alive ? `, ${alive} running` : ''}. Found by reading manifests, never by running anything.` : 'Found by reading manifests, never by running anything.'}
      actions={found.data.length > 0 && <><IconButton icon={RefreshCw} label="Look again" onClick={() => void again()} /><AddFolder onDone={reload} /></>}
    >
      {!project ? (
        <Empty title="Where do you keep your code?" action={<AddFolder first onDone={reload} />}>NEXUS reads package files, compose files and settings to learn how each project runs.</Empty>
      ) : (
        <div className="grid items-start gap-8 lg:grid-cols-[17rem_minmax(0,1fr)]">
          <ul className="grid gap-0.5" aria-label="Projects">
            {found.data.map((item) => {
              const running = Object.values(runs).some((run) => run.project === item.id && run.state === 'running')
              return (
                <li key={item.id}>
                  <button type="button" onClick={() => open('projects', item.id)} aria-current={item.id === project.id ? 'true' : undefined} className={cx('press flex w-full items-center gap-3 rounded-row px-3.5 py-2.5 text-left', item.id === project.id ? 'bg-raised' : 'hover:bg-graphite')}>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-body font-medium">{item.name}</span>
                      <span className={cx('block truncate text-note', item.exists ? 'text-soft' : 'text-amber')}>{item.exists ? item.stack.slice(0, 3).join(', ') : 'The folder is gone'}</span>
                    </span>
                    {running && <span className="size-2 rounded-full bg-cyan" title="Running" />}
                  </button>
                </li>
              )
            })}
          </ul>
          <Detail key={project.id} project={project} onRemoved={() => { open('projects'); reload() }} />
        </div>
      )}
    </Screen>
  )
}
