import { Download, Hand, Play, RotateCcw, Square, Trash2 } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { Automations } from '@/components/Automations'
import { Memories } from '@/components/Memories'
import { PackRow, usePacks } from '@/components/Packs'
import { ALWAYS, Trust } from '@/components/Trust'
import { Button, Card, Choices, cx, FIELD, Loading, Screen, Switch } from '@/components/ui'
import { MyVoice, PHRASES, Wave } from '@/components/Voice'
import { WhoThinks } from '@/components/WhoThinks'
import { api } from '@/lib/api'
import { bytes, percent, place, when } from '@/lib/format'
import { levels } from '@/lib/levels'
import { shell, type Taken } from '@/lib/shell'
import type { Backup, Hears, Missed, Person, WakePhrase } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { speak } from '@/lib/voice'
import { attempt, change, open, toast, useStore } from '@/state/store'
import Diagnostics from './Diagnostics'
import Phone from './Phone'
import Updates from './Updates'

const PAGES = { general: 'Settings', advanced: 'Advanced', phone: 'Phone', diagnostics: 'Diagnostics', updates: 'Updates' } as const
type Page = keyof typeof PAGES
/** Where the links of older versions lead: what they pointed at is on one of the two pages of settings now. */
const MOVED: Record<string, Page> = { model: 'general', voice: 'general', control: 'general', alerts: 'advanced', data: 'advanced' }

function Row({ label, detail, children }: { label: string; detail?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-2.5 py-3.5">
      <div className="min-w-0 max-w-brief flex-1 basis-64"><p className="text-body font-medium">{label}</p>{detail && <p className="mt-1 text-note text-pretty text-soft">{detail}</p>}</div>
      {children}
    </div>
  )
}

function Slider({ label, value, min, max, step, show, onChange }: { label: string; value: number; min: number; max: number; step: number; show: (value: number) => string; onChange: (value: number) => void }) {
  const [now, setNow] = useState(value)
  const [from, setFrom] = useState(value)
  if (from !== value) {
    setFrom(value)
    setNow(value)
  }
  return (
    <label className="flex items-center gap-3">
      <span className="sr-only">{label}</span>
      <input type="range" min={min} max={max} step={step} value={now} onChange={(event) => setNow(Number(event.target.value))} onPointerUp={() => onChange(now)} onKeyUp={() => onChange(now)} className="h-1 w-48 cursor-pointer appearance-none rounded-full bg-line-strong accent-cyan" />
      <span className="num w-16 text-right">{show(now)}</span>
    </label>
  )
}

/** The keys that work over any application. Another program may own one of them already. */
function useTaken(): Taken | null {
  const [taken, setTaken] = useState<Taken | null>(null)
  useEffect(() => {
    void shell.shortcuts().then(setTaken)
    const off = shell.onShortcuts(setTaken)
    return () => void off.then((end) => end())
  }, [])
  return taken
}

const TAKEN = 'Another program already uses this key, so it does nothing here. Choose another one.'
/** Why two sounds were not taken for two claps, for whoever claps and is not heard. */
const MISSED: Record<Exclude<Missed, ''>, string> = {
  unlike: 'Two sudden sounds, but they did not sound like claps. Clap with flat hands, a little closer.',
  apart: 'Two claps, but one was much louder than the other.',
  before: 'Two claps, but something as loud came just before them. Two claps and nothing else.',
  between: 'Two claps, but something as loud came between them. Two claps and nothing else.',
  after: 'Two claps, but something as loud came right after them. Two claps, then stay still for a second.',
  room: 'Two claps, but hardly louder than the room.',
}
/** Counts what the detectors hear, instead of waking: how well this room, this voice and these hands work. */
function Trial() {
  const trial = useStore((state) => state.trial)
  const [running, setRunning] = useState(false)
  useEffect(() => () => void api.remove('/voice/trial').catch(() => undefined), [])
  const begin = async (): Promise<void> => {
    useStore.setState({ trial: null })
    if ((await attempt(api.post('/voice/trial'))) !== undefined) setRunning(true)
  }
  const end = async (): Promise<void> => {
    setRunning(false)
    await attempt(api.remove('/voice/trial'))
  }
  const level = trial ? Math.round(trial.loudest) : null
  return (
    <Card title="Try it" aside={running ? <Button small icon={Square} onClick={() => void end()}>Stop</Button> : <Button small tone="main" icon={Play} onClick={() => void begin()}>Start a trial</Button>}>
      {!running && !trial ? (
        <p className="text-body text-soft">Say the phrases and clap twice, from where you usually sit. NEXUS only counts what it hears, and wakes for nothing. Nothing is recorded.</p>
      ) : (
        <div className="grid gap-4" role="status" aria-live="polite">
          <div className="flex items-center gap-4">
            <Wave from={levels.heard} bars={40} className={cx('h-8', running ? 'text-cyan' : 'text-line-strong')} />
            <span className="num text-soft">{running ? `${Math.round(trial?.seconds ?? 0)} s` : 'Stopped'}</span>
            {level !== null && <span className={cx('num', level < -45 ? 'text-amber' : 'text-soft')}>{level < -45 ? 'Very quiet: is this the right microphone?' : `Loudest ${level} dB`}</span>}
          </div>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {(Object.keys(PHRASES) as WakePhrase[]).map((phrase) => (
              <li key={phrase} className="rounded-row border border-line px-3.5 py-3"><span className="block text-note text-soft">“{PHRASES[phrase]}”</span><span className="figure mt-2 block text-ink">{trial?.phrases[phrase] ?? 0}</span></li>
            ))}
            <li className="rounded-row border border-line px-3.5 py-3"><span className="flex items-center gap-1.5 text-note text-soft"><Hand size={14} aria-hidden />Two claps</span><span className="figure mt-2 block text-ink">{trial?.claps ?? 0}</span></li>
          </ul>
          {trial?.missed && <p className="text-note text-amber">{MISSED[trial.missed]}</p>}
          <p className="text-note text-soft">Counted less often than you called? Come closer, or try the other phrases. Counted when you did not call? Keep one phrase only.</p>
        </div>
      )}
    </Card>
  )
}

const SPOKEN: { value: Hears; label: string }[] = [{ value: 'european', label: 'English or French' }, { value: 'darija', label: 'Darija' }]
/** The part that hears what the user speaks. The other one may stay on the disk, and is not in the way. */
const EARS: Record<Hears, string> = { european: 'ears', darija: 'ears-darija' }

/** The switches of the voice and the language it hears. What they need is offered here until it is installed. */
function Hearing() {
  const settings = useStore((state) => state.settings)!
  const status = useStore((state) => state.voice)
  const assistant = useStore((state) => state.assistant)
  const packs = usePacks(['ears', 'voice'])
  const { microphone, wake_word, phrases, claps, speak: speaks, speaker, hears, shows } = settings.voice
  const native = Boolean(status?.native)
  // The part of the chosen voice comes after the one that every language needs.
  const needed = [EARS[hears], 'voice', status?.people.find((person) => person.id === speaker)?.pack]
  const missing = packs?.filter((pack) => pack.state !== 'ready' && needed.includes(pack.id)) ?? []
  // The engine that reads Darija is not built for every computer.
  const spoken = SPOKEN.filter(({ value }) => value === hears || !packs || packs.some((pack) => pack.id === EARS[value]))
  return (
    <Card title="Voice" aside={<Button small tone="ghost" onClick={() => open('settings', 'advanced')}>Microphone, phrases, voices</Button>}>
      <div className="divide-y divide-line">
        <Switch on={microphone} label="Microphone" detail="Off means off: nothing is opened. Sound is understood on this computer and not saved." onChange={(on) => void change({ voice: { microphone: on } })} />
        {assistant?.mode === 'error' && <p className="py-3 text-body text-amber">{assistant.problem}</p>}
        <Row label="I speak" detail={hears === 'darija' ? 'Darija as it is spoken, with French and English words in it. A whole sentence in French is read less well.' : 'Darija has a hearing of its own. Choose it if that is what you speak.'}><Choices label="I speak" value={hears} onChange={(chosen) => void change({ voice: { hears: chosen } })} options={spoken} /></Row>
        <Switch on={wake_word} disabled={!microphone || (!native && !status?.ears)} label={phrases.length ? `Wake when I say ${phrases.map((phrase) => `“${PHRASES[phrase]}”`).join(' or ')}` : 'Wake when I say its name'} detail="A small detector waits for the phrase. Everything else is dropped at once. After a call it listens on for as long as you talk with it, without its name, and rests after 45 seconds of silence." onChange={(on) => void change({ voice: { wake_word: on } })} />
        {native && <MyVoice />}
        <Switch on={claps} disabled={!microphone || !native} label="Wake when I clap twice" detail={native ? 'Two claps in a row, a quarter to half a second apart, then silence.' : 'This needs the desktop application.'} onChange={(on) => void change({ voice: { claps: on } })} />
        {native && <Row label="When I call it" detail={shows === 'full' ? 'The whole window comes in front of what you are doing. Later answers show in the small one, so that what NEXUS opened for you stays in sight.' : 'The small window comes over what you are doing, and leaves again by itself.'}><Choices label="When I call it" value={shows} onChange={(chosen) => void change({ voice: { shows: chosen } })} options={[{ value: 'small', label: 'Small window' }, { value: 'full', label: 'Whole window' }]} /></Row>}
        <Switch on={speaks} label="Answer aloud" detail="When you spoke to it, in one or two sentences." onChange={(on) => void change({ voice: { speak: on } })} />
      </div>
      {missing.length > 0 && (
        <div className="mt-2 border-t border-line pt-3.5">
          <p className="text-note text-soft">To hear and to speak, NEXUS needs these once. They stay on this computer.</p>
          <ul className="mt-1">{missing.map((pack) => <PackRow key={pack.id} pack={pack} />)}</ul>
        </div>
      )}
    </Card>
  )
}

const KEPT = [{ value: '30', label: '30 days' }, { value: '90', label: '90 days' }, { value: '0', label: 'Until I delete them' }]

/** How long a conversation stays. */
function Kept() {
  const days = useStore((state) => state.settings)!.retention.conversations_days
  const [asking, setAsking] = useState(false)
  // A number of days that an older version saved is shown as what it is.
  const options = KEPT.some((option) => option.value === String(days)) ? KEPT : [{ value: String(days), label: `${days} days` }, ...KEPT]
  const clear = async (): Promise<void> => {
    setAsking(false)
    const done = await attempt(api.remove<{ removed: number }>('/conversations'))
    if (done) toast(done.removed ? `${done.removed} ${done.removed === 1 ? 'conversation' : 'conversations'} deleted.` : 'There was nothing to delete.')
  }
  return (
    <Card title="What is kept">
      <div className="divide-y divide-line">
        <Row label="Conversations" detail="Counted from their last word. The plans that came from them go with them."><Choices label="Keep conversations" value={String(days)} onChange={(chosen) => void change({ retention: { conversations_days: Number(chosen) } })} options={options} /></Row>
        <Row label="Delete every conversation now" detail="One whose plan is still at work stays.">
          {asking ? <span className="flex items-center gap-2 text-note">Delete them all?<Button small tone="bad" onClick={() => void clear()}>Delete</Button><Button small tone="ghost" onClick={() => setAsking(false)}>Keep</Button></span> : <Button small icon={Trash2} onClick={() => setAsking(true)}>Delete all</Button>}
        </Row>
      </div>
    </Card>
  )
}

/** Everything most people set once: who they are, how much NEXUS asks, who thinks, the voice, what it remembers and what it does by itself. */
function Essentials() {
  const settings = useStore((state) => state.settings)!
  const [name, setName] = useState(settings.interface.name)
  return (
    <div className="grid gap-4">
      <Card>
        <div className="divide-y divide-line">
          <Row label="Your name" detail="NEXUS uses it to greet you."><input value={name} onChange={(event) => setName(event.target.value)} onBlur={() => name !== settings.interface.name && void change({ interface: { name } })} aria-label="Your name" maxLength={40} className={cx(FIELD, 'w-64')} /></Row>
          <Switch on={settings.start_with_system} label="Start with Windows" detail="NEXUS starts in the tray, without a window, and waits to be called." onChange={(on) => void change({ start_with_system: on })} />
        </div>
      </Card>
      <Card title="How much it asks">
        <Trust level={settings.trust} onChange={(trust) => void change({ trust, trust_chosen: true })} />
        <p className="mt-4 max-w-read text-note text-pretty text-soft">{ALWAYS}</p>
      </Card>
      <WhoThinks />
      <Hearing />
      <Memories />
      <Automations />
      <Kept />
    </div>
  )
}

/** What is said to NEXUS itself, and answered without a plan. */
const SAID = ['Stop talking', 'Cancel that', 'Stop everything you started', 'Keep listening', 'Repeat that', 'Speak louder', 'Speak more slowly', 'Switch to French', 'What are you doing?', 'Go to sleep', 'Mute your microphone']

function Keys() {
  const settings = useStore((state) => state.settings)!
  const [shortcut, setShortcut] = useState(settings.shortcut)
  const [stop, setStop] = useState(settings.stop_shortcut)
  const taken = useTaken()
  return (
    <Card title="Language and keys">
      <div className="divide-y divide-line">
        <Row label="Answers in" detail="Automatic follows the language you used."><Choices label="Answers in" value={settings.interface.reply_in} onChange={(reply_in) => void change({ interface: { reply_in } })} options={[{ value: 'auto', label: 'Automatic' }, { value: 'en', label: 'English' }, { value: 'fr', label: 'Français' }, { value: 'ary', label: 'Darija' }]} /></Row>
        <Row label="Call NEXUS over any application" detail={taken?.call ? <span className="text-amber">{TAKEN}</span> : 'A key with Ctrl, Alt or Shift, such as Ctrl+Alt+Space.'}><input value={shortcut} onChange={(event) => setShortcut(event.target.value)} onBlur={() => shortcut.trim() && shortcut !== settings.shortcut && void change({ shortcut: shortcut.trim() }).then((saved) => saved && toast('Saved.'))} onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()} aria-label="Shortcut" maxLength={40} spellCheck={false} className={cx(FIELD, 'num w-64')} /></Row>
        <Row label="Stop everything, from any application" detail={taken?.stop ? <span className="text-amber">{TAKEN}</span> : 'Every plan ends, what NEXUS started is stopped, and it stops talking. It works with the window closed.'}><input value={stop} onChange={(event) => setStop(event.target.value)} onBlur={() => stop.trim() && stop !== settings.stop_shortcut && void change({ stop_shortcut: stop.trim() }).then((saved) => saved && toast('Saved.'))} onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()} aria-label="Shortcut to stop everything" maxLength={40} spellCheck={false} className={cx(FIELD, 'num w-64')} /></Row>
        <Row label="In the window"><p className="text-note text-soft"><kbd className="num text-ink">Ctrl K</kbd> order, <kbd className="num text-ink">F</kbd> immersive view, <kbd className="num text-ink">Esc Esc</kbd> stop everything</p></Row>
      </div>
    </Card>
  )
}

function Voices() {
  const settings = useStore((state) => state.settings)!
  const status = useStore((state) => state.voice)
  const packs = usePacks(['ears', 'voice'])
  const [devices, setDevices] = useState<{ id: string; label: string }[]>([])
  const { microphone, wake_word, phrases, greeting, chime, device, speed, volume, speaker } = settings.voice
  const native = Boolean(status?.native)
  useEffect(() => {
    // The service knows the microphones by name. A browser gives the names only after one was allowed.
    if (native) void api.get<string[]>('/voice/devices').then((names) => setDevices(names.map((name) => ({ id: name, label: name })))).catch(() => setDevices([]))
    else void navigator.mediaDevices.enumerateDevices().then((all) => setDevices(all.filter((item) => item.kind === 'audioinput' && item.label).map((item) => ({ id: item.deviceId, label: item.label }))))
  }, [microphone, native])
  const absent = (person: Person): number => packs?.find((pack) => pack.id === person.pack && pack.state !== 'ready')?.missing ?? 0
  const choose = async (person: Person): Promise<void> => {
    if (!(await change({ voice: { speaker: person.id } }))) return
    // The size of his part is written on him. Until it is here, another voice speaks, so nothing is said in his name.
    if (absent(person)) await attempt(api.post(`/downloads/${person.pack}`))
    else if (status?.voice) void speak(`I am ${person.name}. This is how I sound.`, 'en')
  }
  const pick = (phrase: WakePhrase): void => {
    const next = phrases.includes(phrase) ? phrases.filter((other) => other !== phrase) : [...phrases, phrase]
    if (next.length) void change({ voice: { phrases: next } })
  }
  return (
    <>
      <Card title="Hearing">
        <div className="divide-y divide-line">
          {devices.length > 1 && <Row label="Which microphone"><select value={devices.some((item) => item.id === device) ? device : ''} onChange={(event) => void change({ voice: { device: event.target.value } })} aria-label="Microphone" className={cx(FIELD, 'w-64')}><option value="">The usual one</option>{devices.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</select></Row>}
          <Row label="Phrases that wake it" detail="Every phrase is one more thing a room can say by accident.">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Wake phrases">
              {(Object.keys(PHRASES) as WakePhrase[]).map((phrase) => <button key={phrase} type="button" disabled={!wake_word} aria-pressed={phrases.includes(phrase)} onClick={() => pick(phrase)} className={cx('press h-8 rounded-control border px-3 text-note disabled:opacity-50', phrases.includes(phrase) ? 'chosen text-ink' : 'border-line-strong text-soft hover:border-faint hover:text-ink')}>{PHRASES[phrase]}</button>)}
            </div>
          </Row>
          <Switch on={greeting} label="Greet me" detail="By your name, when you call it and say nothing else." onChange={(on) => void change({ voice: { greeting: on } })} />
          <Switch on={chime} label="A soft sound when it wakes and rests" onChange={(on) => void change({ voice: { chime: on } })} />
          <div className="py-3.5">
            <p className="text-body font-medium">What you can say to NEXUS itself</p>
            <ul className="mt-2.5 flex flex-wrap gap-1.5" aria-label="Sentences NEXUS answers by itself">{SAID.map((line) => <li key={line} className="rounded-tag border border-line-strong px-2 py-0.5 text-note text-soft">{line}</li>)}</ul>
            <p className="mt-3 max-w-read text-note text-pretty text-soft">While it speaks, just speak: it stops and hears you, and goes on if that was for somebody else. While it thinks or works, it hears you too: go on with your sentence, ask for the next thing, or say “stop”. A short pause ends nothing, “safi” does. Say “keep listening” and it stays for five minutes of silence. “Mute your microphone” closes the microphone until you open it again from the icon near the clock.</p>
          </div>
        </div>
      </Card>
      {native && microphone && <Trial />}
      <Card title="Speech">
        <div className="divide-y divide-line">
          <Row label="Speed"><Slider label="Speed" value={speed} min={0.6} max={1.8} step={0.05} show={(value) => `${value.toFixed(2)}×`} onChange={(value) => void change({ voice: { speed: value } })} /></Row>
          <Row label="Volume"><Slider label="Volume" value={volume} min={0} max={1} step={0.05} show={(value) => percent(value * 100)} onChange={(value) => void change({ voice: { volume: value } })} /></Row>
        </div>
        <div role="radiogroup" aria-label="Voice" className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
          {status?.people.map((person) => (
            <button
              key={person.id}
              type="button"
              role="radio"
              aria-checked={speaker === person.id}
              onClick={() => void choose(person)}
              className={cx('press group flex items-center justify-between rounded-row border px-3.5 py-2.5 text-left', speaker === person.id ? 'chosen' : 'border-line-strong hover:border-faint')}
            >
              <span><span className="block text-body font-medium">{person.name}</span><span className="text-note text-soft">{person.accent && `${person.accent} `}{person.kind === 'man' ? (person.accent ? 'man' : 'Man') : 'Woman'}, <span className="num">{absent(person) ? `${bytes(absent(person))} to get` : `${person.pitch} Hz`}</span></span></span>
              {absent(person) ? <Download size={14} className="text-faint group-hover:text-ink" aria-hidden /> : <Play size={14} className="text-faint group-hover:text-ink" aria-hidden />}
            </button>
          ))}
        </div>
      </Card>
      <Card title="What the voice needs">{!packs ? <Loading what="Reading the list" /> : <ul>{packs.map((pack) => <PackRow key={pack.id} pack={pack} />)}</ul>}</Card>
    </>
  )
}

/** Every model for this computer, for somebody who wants another one than the one that fits. */
function Models() {
  const { provider, name } = useStore((state) => state.settings)!.model
  const mind = useStore((state) => state.mind)
  const packs = usePacks(['mind'])
  const ready = packs?.filter((pack) => pack.state === 'ready') ?? []
  return (
    <Card title="Models for this computer" aside={provider !== 'ollama' && <Button small tone="ghost" onClick={() => { void change({ model: { provider: 'ollama', url: '', name: '' } }); open('settings') }}>Use Ollama instead</Button>}>
      {!packs ? <Loading what="Reading the list" /> : <ul>{packs.map((pack) => <PackRow key={pack.id} pack={pack} fits={pack.id === mind?.suited.pack} />)}</ul>}
      {provider === 'local' && ready.length > 1 && <div className="border-t border-line pt-3"><Choices label="Use" value={name} onChange={(chosen) => void change({ model: { name: chosen } })} options={ready.map((pack) => ({ value: pack.id, label: pack.name }))} /></div>}
    </Card>
  )
}

function Folders({ paths, forget }: { paths: string[]; forget: (path: string) => void }) {
  return <ul>{paths.map((path) => <li key={path} className="flex items-center justify-between border-t border-line py-2 text-body first:border-0 first:pt-1"><span className="num" title={path}>{place(path)}</span><Button small tone="ghost" onClick={() => forget(path)}>Forget</Button></li>)}</ul>
}

function Stored() {
  const { project_roots: roots, file_roots: added } = useStore((state) => state.settings)!
  const [backups, reload] = useLoad(() => api.get<Backup[]>('/backups'), 'backups')
  const [restoring, setRestoring] = useState<string | null>(null)
  return (
    <>
      <Card title="Copies of the database" aside={<Button small onClick={() => void attempt(api.post('/backups')).then((done) => { if (done) toast('Copied.'); reload() })}>Make a copy</Button>}>
        {backups.state !== 'ready' ? <Loading what="Looking for copies" /> : !backups.data.length ? <p className="text-body text-soft">No copy yet. One is made by itself before every update of the database.</p> : (
          <ul>
            {backups.data.map((copy) => (
              <li key={copy.name} className="flex items-center gap-4 border-t border-line py-2.5 text-body first:border-0 first:pt-1">
                <span className="flex-1">{when(copy.created_at)}</span><span className="num text-faint">{bytes(copy.bytes)}</span>
                {restoring === copy.name ? (
                  <span className="flex items-center gap-2 text-note">Replace what is here now?<Button small tone="bad" onClick={() => { setRestoring(null); void attempt(api.post(`/backups/${encodeURIComponent(copy.name)}/restore`)).then((done) => done && toast('Restored.')) }}>Replace</Button><Button small tone="ghost" onClick={() => setRestoring(null)}>Keep</Button></span>
                ) : <Button small tone="ghost" icon={RotateCcw} onClick={() => setRestoring(copy.name)}>Restore</Button>}
              </li>
            ))}
          </ul>
        )}
      </Card>
      {roots.length > 0 && (
        <Card title="Folders with projects">
          <Folders paths={roots} forget={(root) => void change({ project_roots: roots.filter((other) => other !== root) })} />
        </Card>
      )}
      {added.length > 0 && (
        <Card title="Folders you added to your files">
          <p className="mb-2 max-w-read text-note text-pretty text-soft">NEXUS looks inside your own folders when you ask for a file. These are searched as well.</p>
          <Folders paths={added} forget={(root) => void attempt(api.remove(`/knowledge/folders?path=${encodeURIComponent(root)}`))} />
        </Card>
      )}
    </>
  )
}

/** What few people change, and what is set once for a reason. Nothing here is needed to use NEXUS. */
function Advanced() {
  const settings = useStore((state) => state.settings)!
  const machine = useStore((state) => state.machine)
  const windows = machine?.system.startsWith('Windows') ?? false
  return (
    <div className="grid gap-4">
      <Keys />
      <Voices />
      <Models />
      <Card title="What it may use">
        <div className="divide-y divide-line">
          <Switch on={settings.desktop_control} disabled={!windows} label="Use other applications for me" detail={windows ? 'NEXUS presses buttons and types by name, through the accessibility layer of Windows. It draws a ring around what it is about to use, and asks first. Move the mouse or press Escape twice to stop it.' : 'This works on Windows only.'} onChange={(on) => void change({ desktop_control: on })} />
          <Switch on={settings.vision} label="Read the screen when I ask" detail="One picture, taken when you say so, read on this computer and thrown away. A mark is shown while it looks." onChange={(on) => void change({ vision: on })} />
          <Switch on={settings.alerts.enabled} label="Tell me when something is wrong" detail="A processor or a memory that stays full for a minute, a disk that is nearly full, a battery that runs low. A short peak stays quiet." onChange={(enabled) => void change({ alerts: { enabled } })} />
        </div>
      </Card>
      <Stored />
    </div>
  )
}

export default function Settings() {
  const { detail, version, settings } = useStore((state) => state)
  const page: Page = detail in PAGES ? (detail as Page) : (MOVED[detail] ?? 'general')
  if (!settings) return <Screen title="Settings"><Loading what="Reading your settings" /></Screen>
  return (
    <Screen title="Settings">
      <div className="grid items-start gap-x-10 gap-y-6 lg:grid-cols-[12rem_minmax(0,48rem)]">
        <nav aria-label="Settings" className="flex gap-0.5 max-lg:flex-wrap lg:flex-col">
          {(Object.keys(PAGES) as Page[]).map((name) => <button key={name} type="button" aria-current={name === page ? 'page' : undefined} onClick={() => open('settings', name === 'general' ? '' : name)} className={cx('press h-10 rounded-row px-3.5 text-left text-body whitespace-nowrap', name === page ? 'bg-raised font-medium text-ink' : 'text-soft hover:bg-graphite hover:text-ink')}>{PAGES[name]}</button>)}
          <p className="num mt-5 px-3.5 text-faint max-lg:hidden">NEXUS {version}</p>
        </nav>
        <div key={page}>
          {page !== 'general' && <h2 className="wide mb-5 text-title font-medium">{PAGES[page]}</h2>}
          {{ general: <Essentials />, advanced: <Advanced />, phone: <Phone />, diagnostics: <Diagnostics />, updates: <Updates /> }[page]}
        </div>
      </div>
    </Screen>
  )
}
