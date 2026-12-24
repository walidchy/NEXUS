import { Check, CloudOff, Download, KeyRound, Play, RotateCcw, Trash2 } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { Button, Card, Choices, cx, INPUT, Loading, Screen, Switch, TextField } from '@/components/ui'
import { api } from '@/lib/api'
import { bytes, percent, place, when } from '@/lib/format'
import type { Download as Pack } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { speak } from '@/lib/voice'
import { attempt, change, open, toast, useStore } from '@/state/store'

const PAGES = { general: 'General', model: 'Language model', voice: 'Voice', control: 'Desktop control', alerts: 'Alerts', data: 'Your data' } as const
type Page = keyof typeof PAGES

function Row({ label, detail, children }: { label: string; detail?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-2 py-3.5">
      <div className="min-w-0 max-w-[56ch]"><p className="text-sm font-medium">{label}</p>{detail && <p className="mt-0.5 text-[13px] text-soft">{detail}</p>}</div>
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
      <input type="range" min={min} max={max} step={step} value={now} onChange={(event) => setNow(Number(event.target.value))} onPointerUp={() => onChange(now)} onKeyUp={() => onChange(now)} className="h-1 w-44 cursor-pointer appearance-none rounded-full bg-line-strong accent-cyan" />
      <span className="num w-14 text-right">{show(now)}</span>
    </label>
  )
}

/** One optional part: what it is, how large it is, and where it stands. */
function PackRow({ pack }: { pack: Pack }) {
  const live = useStore((state) => state.downloads[pack.id])
  const { state, done, total, error } = { ...pack, ...live }
  const busy = state === 'downloading' || state === 'unpacking'
  return (
    <li className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line py-3 first:border-0">
      <div className="min-w-52 flex-1">
        <p className="text-sm font-medium">{pack.name}</p>
        <p className="text-[13px] text-soft">{pack.detail} {pack.licence}.</p>
        {busy && (
          <div className="mt-2 flex items-center gap-3" role="status">
            <div className="h-1 flex-1 overflow-hidden rounded-full bg-line"><div className="h-full origin-left bg-cyan transition-transform duration-300" style={{ transform: `scaleX(${total ? done / total : 0})` }} /></div>
            <span className="num text-soft">{state === 'unpacking' ? 'Unpacking' : `${bytes(done)} of ${bytes(total)}`}</span>
          </div>
        )}
        {state === 'failed' && <p className="mt-1 text-[13px] text-red">{error}</p>}
      </div>
      {!busy && <span className="num text-faint">{bytes(state === 'ready' ? pack.bytes : pack.missing)}</span>}
      {state === 'ready' ? (
        <><span className="flex items-center gap-1.5 text-[13px] text-cyan"><Check size={14} aria-hidden />Installed</span><Button small tone="ghost" icon={Trash2} onClick={() => void attempt(api.remove(`/downloads/${pack.id}`))}>Remove</Button></>
      ) : busy ? <Button small onClick={() => void attempt(api.remove(`/downloads/${pack.id}`))}>Stop</Button> : <Button small icon={Download} onClick={() => void attempt(api.post(`/downloads/${pack.id}`))}>{state === 'failed' ? 'Try again' : 'Get it'}</Button>}
    </li>
  )
}

function usePacks(kinds: Pack['kind'][]): Pack[] | null {
  const version = useStore((state) => state.changes.downloads)
  const [found] = useLoad(() => api.get<Pack[]>('/downloads'), 'downloads', version)
  return found.state === 'ready' ? found.data.filter((pack) => kinds.includes(pack.kind)) : null
}

function General() {
  const settings = useStore((state) => state.settings)!
  const [name, setName] = useState(settings.interface.name)
  return (
    <Card>
      <div className="divide-y divide-line">
        <Row label="Your name" detail="NEXUS uses it to greet you."><input value={name} onChange={(event) => setName(event.target.value)} onBlur={() => name !== settings.interface.name && void change({ interface: { name } })} aria-label="Your name" maxLength={40} className={cx(INPUT, 'w-56')} /></Row>
        <Row label="Answers in" detail="Automatic follows the language you used."><Choices label="Answers in" value={settings.interface.reply_in} onChange={(reply_in) => void change({ interface: { reply_in } })} options={[{ value: 'auto', label: 'Automatic' }, { value: 'en', label: 'English' }, { value: 'fr', label: 'Français' }, { value: 'ary', label: 'Darija' }]} /></Row>
        <Row label="Core" detail="Eco draws fewer needles and fewer pictures a second, for a laptop on battery."><Choices label="Core" value={settings.interface.preset} onChange={(preset) => void change({ interface: { preset } })} options={[{ value: 'eco', label: 'Eco' }, { value: 'balanced', label: 'Balanced' }, { value: 'high', label: 'High' }]} /></Row>
        <Row label="Motion"><Choices label="Motion" value={settings.interface.motion} onChange={(motion) => void change({ interface: { motion } })} options={[{ value: 'system', label: 'As the system' }, { value: 'full', label: 'Full' }, { value: 'reduced', label: 'Reduced' }]} /></Row>
        <Row label="Shortcuts"><p className="text-[13px] text-soft"><kbd className="num text-ink">Ctrl K</kbd> order, <kbd className="num text-ink">F</kbd> immersive view, <kbd className="num text-ink">Esc Esc</kbd> stop everything</p></Row>
      </div>
    </Card>
  )
}

function Model() {
  const settings = useStore((state) => state.settings)!
  const mind = useStore((state) => state.mind)
  const packs = usePacks(['mind'])
  const { provider, url, name } = settings.model
  const [address, setAddress] = useState(url)
  const [model, setModel] = useState(name)
  const [key, setKey] = useState('')
  const [names, setNames] = useState<string[]>([])
  useEffect(() => {
    if (provider === 'ollama') void api.get<string[]>(`/mind/ollama?url=${encodeURIComponent(url)}`).then(setNames).catch(() => setNames([]))
  }, [provider, url])
  const choose = (next: typeof provider): void => {
    const ready = packs?.find((pack) => pack.state === 'ready')
    void change({ model: { provider: next, url: '', name: next === 'local' ? (ready?.id ?? 'mind-small') : '' } })
    setAddress('')
    setModel('')
  }
  return (
    <div className="grid gap-3">
      <Card>
        <Row label="Who answers open questions" detail="Orders never need a model. With one, NEXUS also answers questions, explains errors and reads unusual sentences. It can propose a step, never run one.">
          <Choices label="Model" value={provider} onChange={choose} options={[{ value: 'none', label: 'Nobody' }, { value: 'local', label: 'This computer' }, { value: 'ollama', label: 'Ollama' }, { value: 'openai', label: 'A service' }]} />
        </Row>
        <p className={cx('flex items-center gap-2 border-t border-line pt-3 text-sm', mind?.private ? 'text-soft' : 'text-amber')}>
          {mind?.private ? <CloudOff size={15} aria-hidden /> : <KeyRound size={15} aria-hidden />}
          {provider === 'none' ? 'Nothing leaves this computer.' : mind?.private ? `${mind.label}. ${mind.ready ? 'Ready, and nothing leaves this computer.' : 'Not ready yet.'}` : 'Your questions, and the passages needed to answer them, are sent to this service.'}
        </p>
      </Card>
      {provider === 'local' && (
        <Card title="Models for this computer">
          {!packs ? <Loading what="Reading the list" /> : <ul>{packs.map((pack) => <PackRow key={pack.id} pack={pack} />)}</ul>}
          {packs && packs.filter((pack) => pack.state === 'ready').length > 1 && <div className="border-t border-line pt-3"><Choices label="Use" value={name} onChange={(chosen) => void change({ model: { name: chosen } })} options={packs.filter((pack) => pack.state === 'ready').map((pack) => ({ value: pack.id, label: pack.name }))} /></div>}
        </Card>
      )}
      {(provider === 'ollama' || provider === 'openai') && (
        <Card title={provider === 'ollama' ? 'Ollama' : 'An OpenAI-compatible service'}>
          <form className="grid gap-4 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); void change({ model: { url: address, name: model } }).then((saved) => saved && toast('Saved.')) }}>
            <TextField label="Address" value={address} onChange={(event) => setAddress(event.target.value)} placeholder={provider === 'ollama' ? 'http://127.0.0.1:11434' : 'https://api.openai.com/v1'} />
            <TextField label="Model" value={model} onChange={(event) => setModel(event.target.value)} list="models" />
            <datalist id="models">{names.map((item) => <option key={item} value={item} />)}</datalist>
            <div className="sm:col-span-2"><Button type="submit" tone="main" disabled={!model}>Use this model</Button></div>
          </form>
          {provider === 'openai' && (
            <form className="mt-5 flex items-end gap-2 border-t border-line pt-4" onSubmit={(event) => { event.preventDefault(); void attempt(api.put('/mind/key', { key })).then((saved) => { if (saved) { setKey(''); toast('Saved in the system’s own password store.') } }) }}>
              <TextField label={mind?.key_saved ? 'Key (one is saved)' : 'Key'} type="password" value={key} onChange={(event) => setKey(event.target.value)} className="flex-1" />
              <Button type="submit" disabled={!key}>Save the key</Button>
              {mind?.key_saved && <Button tone="ghost" onClick={() => void attempt(api.remove('/mind/key')).then(() => toast('Removed.'))}>Remove</Button>}
            </form>
          )}
        </Card>
      )}
    </div>
  )
}

function Voices() {
  const settings = useStore((state) => state.settings)!
  const status = useStore((state) => state.voice)
  const packs = usePacks(['ears', 'voice'])
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([])
  const { microphone, wake_word, device, speak: speaks, speed, volume, speaker } = settings.voice
  useEffect(() => {
    // The names of microphones are given only after the user has allowed one.
    void navigator.mediaDevices.enumerateDevices().then((all) => setDevices(all.filter((item) => item.kind === 'audioinput' && item.label)))
  }, [microphone])
  return (
    <div className="grid gap-3">
      <Card title="What it needs">{!packs ? <Loading what="Reading the list" /> : <ul>{packs.map((pack) => <PackRow key={pack.id} pack={pack} />)}</ul>}</Card>
      <Card title="Hearing">
        <div className="divide-y divide-line">
          <Switch on={microphone} label="Microphone" detail="Off means off: nothing is opened. Sound is understood on this computer and never saved." onChange={(on) => void change({ voice: { microphone: on } })} />
          <Switch on={wake_word} disabled={!microphone || !status?.ears} label="Answer to “Nexus”" detail="Keeps the microphone open and waits for its name. Everything else is dropped at once." onChange={(on) => void change({ voice: { wake_word: on } })} />
          {devices.length > 1 && <Row label="Which microphone"><select value={device} onChange={(event) => void change({ voice: { device: event.target.value } })} aria-label="Microphone" className={cx(INPUT, 'w-64')}><option value="">The usual one</option>{devices.map((item) => <option key={item.deviceId} value={item.deviceId}>{item.label}</option>)}</select></Row>}
          <p className="pt-3 text-[13px] text-faint">Understands spoken English and French. Darija works when you type it.</p>
        </div>
      </Card>
      <Card title="Speech">
        <div className="divide-y divide-line">
          <Switch on={speaks} label="Answer aloud" detail="When you spoke to it, or in the immersive view." onChange={(on) => void change({ voice: { speak: on } })} />
          <Row label="Speed"><Slider label="Speed" value={speed} min={0.7} max={1.5} step={0.05} show={(value) => `${value.toFixed(2)}×`} onChange={(value) => void change({ voice: { speed: value } })} /></Row>
          <Row label="Volume"><Slider label="Volume" value={volume} min={0} max={1} step={0.05} show={(value) => percent(value * 100)} onChange={(value) => void change({ voice: { volume: value } })} /></Row>
        </div>
        <div role="radiogroup" aria-label="Voice" className="mt-3 grid grid-cols-2 gap-1.5 sm:grid-cols-3 lg:grid-cols-5">
          {status?.people.map((person) => (
            <button
              key={person.id}
              type="button"
              role="radio"
              aria-checked={speaker === person.id}
              onClick={() => void change({ voice: { speaker: person.id } }).then((saved) => { if (saved && status.voice) void speak(`I am ${person.name}. This is how I sound.`, 'en') })}
              className={cx('group flex items-center justify-between rounded-xl border px-3 py-2 text-left transition-colors', speaker === person.id ? 'border-cyan/60 bg-cyan/[0.07]' : 'border-line hover:border-line-strong')}
            >
              <span><span className="block text-sm">{person.name}</span><span className="text-[12.5px] text-faint">{person.kind === 'man' ? 'Man' : 'Woman'}, {person.pitch} Hz</span></span>
              <Play size={13} className="text-faint group-hover:text-ink" aria-hidden />
            </button>
          ))}
        </div>
      </Card>
    </div>
  )
}

function Control() {
  const settings = useStore((state) => state.settings)!
  const machine = useStore((state) => state.machine)
  const windows = machine?.system.startsWith('Windows') ?? false
  return (
    <Card>
      <div className="divide-y divide-line">
        <Switch on={settings.desktop_control} disabled={!windows} label="Use other applications for me" detail={windows ? 'NEXUS presses buttons and types by name, through the accessibility layer of Windows. It draws a ring around what it is about to use, and asks first. Move the mouse or press Escape twice to stop it.' : 'This works on Windows only.'} onChange={(on) => void change({ desktop_control: on })} />
        <Switch on={settings.vision} label="Read the screen when I ask" detail="One picture, taken when you say so, read on this computer and thrown away. A mark is shown while it looks." onChange={(on) => void change({ vision: on })} />
      </div>
    </Card>
  )
}

function Alerts() {
  const { alerts } = useStore((state) => state.settings)!
  const limits = [['cpu', 'Processor over'], ['memory', 'Memory over'], ['disk', 'Disk fuller than'], ['battery', 'Battery under']] as const
  return (
    <Card>
      <div className="divide-y divide-line">
        <Switch on={alerts.enabled} label="Tell me when something is wrong" detail={`A limit has to be passed for ${alerts.hold_seconds} seconds, so a short peak stays quiet.`} onChange={(enabled) => void change({ alerts: { enabled } })} />
        {limits.map(([key, label]) => <Row key={key} label={label}><Slider label={label} value={alerts[key]} min={key === 'battery' ? 5 : 50} max={key === 'battery' ? 50 : 99} step={1} show={percent} onChange={(value) => void change({ alerts: { [key]: value } })} /></Row>)}
      </div>
    </Card>
  )
}

function Data() {
  const { retention, project_roots: roots } = useStore((state) => state.settings)!
  const [backups, reload] = useLoad(() => api.get<{ name: string; created_at: string; bytes: number }[]>('/backups'), 'backups')
  const [restoring, setRestoring] = useState<string | null>(null)
  return (
    <div className="grid gap-3">
      <Card title="What is kept">
        <div className="divide-y divide-line">
          <Row label="Readings of this computer"><Slider label="Days of readings" value={retention.metrics_days} min={1} max={30} step={1} show={(value) => `${value} d`} onChange={(metrics_days) => void change({ retention: { metrics_days } })} /></Row>
          <Row label="Conversations" detail="0 keeps them until you delete them."><Slider label="Days of conversations" value={retention.conversations_days} min={0} max={365} step={5} show={(value) => (value ? `${value} d` : 'Always')} onChange={(conversations_days) => void change({ retention: { conversations_days } })} /></Row>
          <Row label="Memories nobody uses"><Slider label="Days of memories" value={retention.memories_days} min={0} max={365} step={5} show={(value) => (value ? `${value} d` : 'Always')} onChange={(memories_days) => void change({ retention: { memories_days } })} /></Row>
        </div>
      </Card>
      <Card title="Copies of the database" aside={<Button small onClick={() => void attempt(api.post('/backups')).then((done) => { if (done) toast('Copied.'); reload() })}>Make a copy</Button>}>
        {backups.state !== 'ready' ? <Loading what="Looking for copies" /> : !backups.data.length ? <p className="text-sm text-soft">No copy yet. One is made by itself before every update of the database.</p> : (
          <ul>
            {backups.data.map((copy) => (
              <li key={copy.name} className="flex items-center gap-4 border-t border-line py-2.5 text-sm first:border-0">
                <span className="flex-1">{when(copy.created_at)}</span><span className="num text-faint">{bytes(copy.bytes)}</span>
                {restoring === copy.name ? (
                  <span className="flex items-center gap-2 text-[13px]">Replace what is here now?<Button small tone="bad" onClick={() => { setRestoring(null); void attempt(api.post(`/backups/${encodeURIComponent(copy.name)}/restore`)).then((done) => done && toast('Restored.')) }}>Replace</Button><Button small tone="ghost" onClick={() => setRestoring(null)}>Keep</Button></span>
                ) : <Button small tone="ghost" icon={RotateCcw} onClick={() => setRestoring(copy.name)}>Restore</Button>}
              </li>
            ))}
          </ul>
        )}
      </Card>
      {roots.length > 0 && (
        <Card title="Folders with projects">
          <ul>{roots.map((root) => <li key={root} className="flex items-center justify-between border-t border-line py-1.5 text-sm first:border-0"><span className="num" title={root}>{place(root)}</span><Button small tone="ghost" onClick={() => void change({ project_roots: roots.filter((other) => other !== root) })}>Forget</Button></li>)}</ul>
        </Card>
      )}
    </div>
  )
}

export default function Settings() {
  const { detail, version, settings } = useStore((state) => state)
  const page: Page = detail in PAGES ? (detail as Page) : 'general'
  if (!settings) return <Screen title="Settings"><Loading what="Reading your settings" /></Screen>
  return (
    <Screen title="Settings">
      <div className="grid max-w-5xl items-start gap-6 lg:grid-cols-[180px_1fr]">
        <nav aria-label="Settings" className="flex gap-0.5 overflow-auto lg:flex-col">
          {(Object.keys(PAGES) as Page[]).map((name) => <button key={name} type="button" aria-current={name === page ? 'page' : undefined} onClick={() => open('settings', name)} className={cx('h-9 rounded-lg px-3 text-left text-sm whitespace-nowrap transition-colors', name === page ? 'bg-raised text-ink' : 'text-soft hover:text-ink')}>{PAGES[name]}</button>)}
          <p className="num mt-4 px-3 text-faint max-lg:hidden">NEXUS {version}</p>
        </nav>
        <div key={page}>{{ general: <General />, model: <Model />, voice: <Voices />, control: <Control />, alerts: <Alerts />, data: <Data /> }[page]}</div>
      </div>
    </Screen>
  )
}
