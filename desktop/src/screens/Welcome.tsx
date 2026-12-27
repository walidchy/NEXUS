import { motion } from 'motion/react'
import { ArrowRight, Check, Download, FolderOpen, Mic } from 'lucide-react'
import { type SubmitEvent, useState } from 'react'
import { ALWAYS, Trust } from '@/components/Trust'
import { Button, cx, INPUT, Switch } from '@/components/ui'
import { Core } from '@/core/Core'
import { api, inTauri } from '@/lib/api'
import { bytes, plural } from '@/lib/format'
import { MOVE } from '@/lib/motion'
import { shell } from '@/lib/shell'
import type { Download as Pack, Project, Settings } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { rememberAsked } from '@/lib/voice'
import { attempt, change, useStore } from '@/state/store'

const STEPS = 5

/**
 * The first minutes: a name, the folder with the code, the optional parts, how much NEXUS may do without asking, and
 * whether it may listen for its name. What is allowed here is allowed once, and not asked again every day.
 */
export function Welcome() {
  const [step, setStep] = useState(0)
  const [name, setName] = useState('')
  const [path, setPath] = useState('')
  const [found, setFound] = useState<Project[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [startup, setStartup] = useState(false)
  const [trust, setTrust] = useState<Settings['trust']>('full')
  const [hands, setHands] = useState(true)
  // The service says which computer this is. The window may be a browser on another one.
  const windows = useStore((state) => state.machine?.system.startsWith('Windows') ?? false)
  const version = useStore((state) => state.changes.downloads)
  const live = useStore((state) => state.downloads)
  const [packs] = useLoad(() => api.get<Pack[]>('/downloads'), 'welcome', version)
  const end = (): void => useStore.setState({ firstRun: false })
  const next = (): void => (step === STEPS - 1 ? end() : setStep(step + 1))
  /** The microphone opens only here, after the user has read what that means and said yes. */
  const finish = async (handsFree: boolean): Promise<void> => {
    const wanted = { ...(handsFree ? { voice: { microphone: true, wake_word: true } } : {}), ...(startup ? { start_with_system: true } : {}) }
    if (Object.keys(wanted).length) await change(wanted)
    rememberAsked()
    end()
  }

  const look = async (folder: string): Promise<void> => {
    setBusy(true)
    setPath(folder)
    setFound((await attempt(api.post<Project[]>('/projects/scan', { path: folder }))) ?? null)
    setBusy(false)
  }
  const get = async (pack: Pack): Promise<void> => {
    await attempt(api.post(`/downloads/${pack.id}`))
    if (pack.kind === 'mind') await change({ model: { provider: 'local', name: pack.id } })
  }
  // One model is offered, not a list: the one that fits the memory of this computer.
  const fitting = useStore((state) => state.mind?.suited.pack) ?? 'mind-large'
  const offered = packs.state === 'ready' ? packs.data.filter((pack) => pack.kind !== 'mind' || pack.id === fitting) : []

  return (
    <div className="relative h-full overflow-hidden">
      <div className="absolute inset-0 max-md:opacity-30 md:left-[38%]"><Core phase={step === 1 && busy ? 'executing' : 'idle'} labels={false} /></div>
      <div className="relative flex h-full max-w-xl flex-col justify-center px-12 max-md:px-6">
        <ol className="mb-8 flex gap-1.5" aria-label={`Step ${step + 1} of ${STEPS}`}>{Array.from({ length: STEPS }, (_, index) => <li key={index} className={cx('h-0.5 w-10 rounded-full transition-colors duration-(--move)', index <= step ? 'bg-cyan' : 'bg-line-strong')} />)}</ol>
        <motion.div key={step} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={MOVE}>
          {step === 0 && (
            <form onSubmit={(event: SubmitEvent) => { event.preventDefault(); void change({ interface: { name: name.trim() } }).then(next) }}>
              <h1 className="wide text-display font-medium">Your computer, one sentence away</h1>
              <p className="mt-4 max-w-md text-lead text-pretty text-soft">Say what you need. NEXUS shows its plan, does it, and checks that it worked.</p>
              <div className="mt-8 flex max-w-sm gap-2">
                <input value={name} autoFocus onChange={(event) => setName(event.target.value)} maxLength={40} placeholder="Your name" aria-label="Your name" className={cx(INPUT, 'h-11')} />
                <Button type="submit" tone="main" className="h-11" icon={ArrowRight}>Begin</Button>
              </div>
              <p className="mt-4 text-note text-soft">No account. Everything stays on this computer.</p>
            </form>
          )}
          {step === 1 && (
            <>
              <h1 className="wide text-display font-medium">Where is your work?</h1>
              <p className="mt-3 max-w-md text-pretty text-soft">NEXUS reads the manifests of your projects to learn how to start them. It runs nothing.</p>
              <form className="mt-7 flex max-w-md gap-2" onSubmit={(event: SubmitEvent) => { event.preventDefault(); if (path.trim()) void look(path.trim()) }}>
                <input value={path} autoFocus onChange={(event) => setPath(event.target.value)} placeholder={navigator.userAgent.includes('Windows') ? 'C:\\Users\\you\\code' : '~/code'} aria-label="Folder with your projects" spellCheck={false} className={cx(INPUT, 'h-11')} />
                {inTauri && <Button className="h-11" icon={FolderOpen} onClick={() => void shell.pickFolder().then((folder) => (folder ? look(folder) : undefined))}>Browse</Button>}
                <Button type="submit" className="h-11" disabled={busy || !path.trim()}>{busy ? 'Looking' : 'Look'}</Button>
              </form>
              {found && (
                <div className="mt-5 max-w-md">
                  <p className="text-body">{found.length ? `${plural(found.length, 'project')} found` : 'No project here. Try the folder above it.'}</p>
                  <ul className="quiet-scroll mt-2 max-h-40">{found.map((project) => <li key={project.id} className="flex justify-between gap-4 border-t border-line py-1.5 text-body"><span className="truncate">{project.name}</span><span className="truncate text-meta text-faint">{project.stack.slice(0, 3).join(', ')}</span></li>)}</ul>
                </div>
              )}
              <div className="mt-8 flex gap-2"><Button tone={found?.length ? 'main' : 'plain'} className="h-11" onClick={next}>{found?.length ? 'Continue' : 'Skip this'}</Button></div>
            </>
          )}
          {step === 2 && (
            <>
              <h1 className="wide text-display font-medium">Give it a voice</h1>
              <p className="mt-3 max-w-md text-pretty text-soft">All optional, all local. NEXUS works without them, and you can get them later in Settings.</p>
              <ul className="mt-6 max-w-md">
                {offered.map((pack) => {
                  const { state, done, total } = { ...pack, ...live[pack.id] }
                  const busyPack = state === 'downloading' || state === 'unpacking'
                  return (
                    <li key={pack.id} className="flex items-center gap-4 border-t border-line py-3">
                      <div className="min-w-0 flex-1">
                        <p className="text-body font-medium">{pack.kind === 'mind' ? 'A language model' : pack.name}</p>
                        <p className="text-note text-soft">{pack.detail}</p>
                        {busyPack && <div className="mt-2 h-1 overflow-hidden rounded-full bg-line"><div className="h-full origin-left bg-cyan transition-transform" style={{ transform: `scaleX(${total ? done / total : 0})` }} /></div>}
                      </div>
                      {state === 'ready' ? <Check size={18} className="text-cyan" aria-label="Installed" /> : <Button small icon={Download} disabled={busyPack} onClick={() => void get(pack)}>{busyPack ? (state === 'unpacking' ? 'Unpacking' : `${Math.round((done / Math.max(1, total)) * 100)}%`) : bytes(pack.missing)}</Button>}
                    </li>
                  )
                })}
              </ul>
              <div className="mt-7"><Button tone="main" className="h-11" icon={ArrowRight} onClick={next}>Continue</Button></div>
            </>
          )}
          {step === 3 && (
            <>
              <h1 className="wide text-display font-medium">How much may it do without asking?</h1>
              <p className="mt-3 max-w-md text-pretty text-soft">You choose it once, here. NEXUS does not ask again every time, and you can change it in Settings.</p>
              <div className="mt-5 max-w-md"><Trust level={trust} onChange={setTrust} /></div>
              {windows && trust === 'full' && <div className="mt-2 max-w-md border-t border-line"><Switch on={hands} label="Also in other applications" detail="It may press buttons and type in the windows of other programs, and read the screen when you ask." onChange={setHands} /></div>}
              <p className="mt-4 max-w-md text-note text-pretty text-soft">{ALWAYS}</p>
              <div className="mt-6"><Button tone="main" className="h-11" icon={ArrowRight} onClick={() => void change({ trust, trust_chosen: true, ...(windows && trust === 'full' && hands ? { desktop_control: true, vision: true } : {}) }).then(next)}>Continue</Button></div>
            </>
          )}
          {step === 4 && (
            <>
              <h1 className="wide text-display font-medium">Call it by its name</h1>
              <p className="mt-3 max-w-md text-pretty text-soft">With hands-free on, you call NEXUS once with “Hey Jarvis”. From then on it listens for what you say next, until you say “go to sleep”. You never press the microphone.</p>
              <ul className="mt-5 max-w-md space-y-2.5 text-note text-soft">
                <li>The microphone stays open while NEXUS runs, also when its window is closed. A mark shows it, here and near the clock, and one click turns it off.</li>
                <li>Until it is called, a small detector looks for the phrase and drops everything else at once. After that, what is said is understood on this computer. Nothing is recorded, and nothing is sent anywhere.</li>
                <li>“Go to sleep” ends a conversation. “Mute your microphone” closes the microphone.</li>
              </ul>
              {inTauri && <div className="mt-4 max-w-md border-t border-line"><Switch on={startup} label="Start with Windows" detail="In the tray, without a window, so it is there when you call it." onChange={setStartup} /></div>}
              <div className="mt-7 flex flex-wrap gap-2">
                <Button tone="main" className="h-11" icon={Mic} onClick={() => void finish(true)}>Turn on hands-free</Button>
                <Button className="h-11" onClick={() => void finish(false)}>Not now</Button>
              </div>
              <p className="mt-4 text-note text-soft">Until you say yes, the microphone stays closed. You can change this in Settings, under Voice.</p>
            </>
          )}
        </motion.div>
      </div>
    </div>
  )
}
