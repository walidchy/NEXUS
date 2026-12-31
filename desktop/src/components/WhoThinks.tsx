import { Check, CloudOff, KeyRound, LoaderCircle, RotateCw, TriangleAlert } from 'lucide-react'
import { type SubmitEvent, useEffect, useState } from 'react'
import { PackRow, usePacks } from '@/components/Packs'
import { Button, Card, Choices, cx, FIELD, Switch, TextField } from '@/components/ui'
import { api } from '@/lib/api'
import type { Mind, Settings, Tried, Why } from '@/lib/types'
import { attempt, change, useStore } from '@/state/store'

type Provider = Settings['model']['provider']

/** The services NEXUS knows. Each needs only a key, and says where it is made. */
export const SERVICES: Partial<Record<Provider, { name: string; made: string }>> = {
  claude: { name: 'Claude', made: 'platform.claude.com, under API keys' },
  openai: { name: 'OpenAI', made: 'platform.openai.com, under API keys' },
  gemini: { name: 'Gemini', made: 'aistudio.google.com, under API keys' },
}
const CHOICES: { value: Provider; label: string }[] = [
  { value: 'none', label: 'Nobody' }, { value: 'local', label: 'This computer' }, { value: 'claude', label: 'Claude' },
  { value: 'openai', label: 'OpenAI' }, { value: 'gemini', label: 'Gemini' }, { value: 'service', label: 'Another service' },
]
/** What to do about it, after the words of the service itself. */
const THEN: Record<Why, string> = {
  credit: 'Add credit on its site, then press Try again.',
  key: 'Check that the whole key was copied, and paste it once more.',
  locked: '',
  busy: 'It is asked again with your next request.',
  offline: 'It is asked again with your next request.',
  request: '',
  other: '',
}
const minutes = (seconds: number): string => (seconds > 90 ? `${Math.ceil(seconds / 60)} minutes` : 'a minute')

/** What came back from the one tiny question, in words. */
function Outcome({ tried }: { tried: Tried }) {
  return (
    <p className={cx('flex items-start gap-2 text-body text-pretty', tried.works ? 'text-ink' : 'text-amber')}>
      {tried.works ? <Check size={16} className="mt-1 shrink-0 text-cyan" aria-hidden /> : <TriangleAlert size={16} className="mt-1 shrink-0" aria-hidden />}
      <span className="selectable min-w-0 break-words">{tried.works ? `${tried.label} answered. It thinks for NEXUS from now on.` : `${tried.problem} ${tried.why ? THEN[tried.why] : ''}`}</span>
    </p>
  )
}

/** Which of its models answers. NEXUS picked a quick one; here is the rest of what the key may use. */
function Model({ name, label, onPick }: { name: string; label: string; onPick: (name: string) => void }) {
  const [names, setNames] = useState<string[]>([])
  useEffect(() => void api.get<string[]>('/mind/models').then(setNames).catch(() => setNames([])), [])
  if (names.length < 2) return null
  return (
    <label className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-4 text-body">
      <span className="min-w-0 flex-1 basis-60"><span className="font-medium">Model</span><span className="mt-0.5 block text-note text-soft">The quickest one that can work with tools is chosen for you. A larger one costs more.</span></span>
      <select value={names.includes(name) ? name : ''} onChange={(event) => onPick(event.target.value)} aria-label={`Model of ${label}`} className={cx(FIELD, 'w-64')}>
        {!names.includes(name) && <option value="">{name || 'The usual one'}</option>}
        {names.map((item) => <option key={item} value={item}>{item}</option>)}
      </select>
    </label>
  )
}

/** One form and one button: everything is saved, the service is asked one tiny question, and the answer is told. */
function Service({ provider, mind, saved, tried, onTried }: { provider: Provider; mind: Mind; saved: Settings['model']; tried: Tried | null; onTried: (tried: Tried | null) => void }) {
  const known = SERVICES[provider]
  const chosen = provider === saved.provider
  const kept = known ? mind.keys.includes(provider) : chosen && mind.key_saved
  const [url, setUrl] = useState(chosen ? saved.url : '')
  const [name, setName] = useState(chosen && !known ? saved.name : '')
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [names, setNames] = useState<string[]>([])
  useEffect(() => {
    if (provider === 'ollama') void api.get<string[]>(`/mind/ollama?url=${encodeURIComponent(url)}`).then(setNames).catch(() => setNames([]))
  }, [provider, url])
  const save = async (picked = name): Promise<void> => {
    setBusy(true)
    onTried(null)
    const found = await attempt(api.put<Tried>('/mind', { provider, key, url, name: picked }))
    setBusy(false)
    if (!found) return
    setKey('')
    onTried(found)
  }
  const complete = known ? Boolean(key || kept) : Boolean(name && (url || provider === 'ollama'))
  const again = chosen && kept && !key
  return (
    <form className="mt-4 grid gap-4 border-t border-line pt-4" onSubmit={(event: SubmitEvent) => { event.preventDefault(); void save() }}>
      {!known && (
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Address" value={url} onChange={(event) => setUrl(event.target.value)} placeholder={provider === 'ollama' ? 'http://127.0.0.1:11434' : 'https://api.example.com/v1'} />
          <TextField label="Model" value={name} onChange={(event) => setName(event.target.value)} list="models" />
          <datalist id="models">{names.map((item) => <option key={item} value={item} />)}</datalist>
        </div>
      )}
      {provider !== 'ollama' && (
        <TextField
          label={kept ? 'Key (one is saved)' : 'Key'} type="password" value={key} onChange={(event) => setKey(event.target.value)}
          hint={`${known ? `Made at ${known.made}. ` : 'Leave it empty when the service needs none. '}It is kept in the password store of your system, and goes to ${known?.name ?? 'this address'} and to nobody else.`}
        />
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" tone="main" disabled={busy || !complete} icon={again && !busy ? RotateCw : undefined}>
          {busy && <LoaderCircle size={16} className="animate-spin" aria-hidden />}{busy ? 'Asking it something' : again ? 'Try again' : 'Save and try it'}
        </Button>
        {chosen && kept && <Button tone="ghost" disabled={busy} onClick={() => { onTried(null); void attempt(api.remove('/mind/key')) }}>Remove the key</Button>}
      </div>
      <div role="status" aria-live="polite" className="empty:hidden">{tried && <Outcome tried={tried} />}</div>
      {known && chosen && kept && !busy && <Model key={`${provider} ${tried?.works}`} name={saved.name} label={known.name} onPick={(picked) => void save(picked)} />}
    </form>
  )
}

/** The model on this computer: who thinks when it is chosen, and who stands in when a service cannot answer. */
function Here({ mind, name, standing }: { mind: Mind; name: string; standing: boolean }) {
  const packs = usePacks(['mind'])
  const fitting = mind.suited.pack
  const steps = useStore((state) => state.settings?.model.stand_in ?? false)
  const shown = packs?.filter((pack) => pack.id === fitting || (!standing && pack.id === name)) ?? []
  return (
    <div className="mt-4 border-t border-line pt-3">
      {standing && (
        <Switch
          label="Let the model on this computer stand in"
          detail={mind.spare ? `${mind.spare} answers when the service cannot, more slowly and less well.` : 'For when the service cannot answer. While this is off, nobody but the service you chose thinks for you.'}
          on={steps}
          onChange={(on) => void change({ model: { stand_in: on } })}
        />
      )}
      {(!standing || (steps && !mind.spare)) && <ul>{shown.map((pack) => <PackRow key={pack.id} pack={pack} fits={pack.id === fitting} />)}</ul>}
    </div>
  )
}

/** Who thinks: nobody, a model on this computer that NEXUS chose to fit it, or a service with a key. */
export function WhoThinks() {
  const saved = useStore((state) => state.settings)!.model
  const mind = useStore((state) => state.mind)
  const packs = usePacks(['mind'])
  // A service is looked at first, and thinks only once its form was sent. The other two are chosen with one press.
  const [looking, setLooking] = useState<Provider | null>(null)
  const [asking, setAsking] = useState(false)
  // What the form has just heard. It is told beside its button, so the box above does not say it again.
  const [tried, setTried] = useState<Tried | null>(null)
  if (!mind) return null
  const provider = looking ?? saved.provider
  const online = provider !== 'none' && provider !== 'local'
  const service = SERVICES[provider]?.name ?? (provider === 'ollama' ? 'Ollama' : 'this service')
  const choose = (next: Provider): void => {
    setTried(null)
    if (next !== 'none' && next !== 'local') return setLooking(next === saved.provider ? null : next)
    setLooking(null)
    // The model that fits this computer if it is installed, else one that is, else the one that fits: it is
    // offered for download right below.
    const installed = packs?.filter((pack) => pack.state === 'ready') ?? []
    const local = installed.find((pack) => pack.id === mind.suited.pack)?.id ?? installed.at(-1)?.id ?? mind.suited.pack
    void change({ model: { provider: next, url: '', name: next === 'local' ? local : '' } })
  }
  const again = async (): Promise<void> => {
    setAsking(true)
    await attempt(api.post<Tried>('/mind/again'))
    setAsking(false)
  }
  const stays = provider === 'none' || provider === 'local' || (provider === saved.provider && mind.private)
  const rest = provider === saved.provider && !tried ? mind.resting : null
  return (
    <Card title="Who thinks">
      <div className="py-3.5">
        <p className="max-w-read text-note text-pretty text-soft">Plain orders never need a language model. With one, NEXUS carries out tasks of several steps by itself, looks things up and answers questions. Every step still passes the level above.</p>
        <div className="mt-3.5"><Choices label="Language model" value={provider} onChange={choose} options={provider === 'ollama' ? [...CHOICES, { value: 'ollama', label: 'Ollama' }] : CHOICES} /></div>
      </div>
      {rest && (
        <div className="mb-3.5 flex flex-wrap items-center gap-x-4 gap-y-2.5 rounded-row border border-amber/35 bg-amber/8 px-3.5 py-3" role="status">
          <p className="selectable min-w-0 flex-1 basis-80 text-body text-pretty break-words">{rest.problem}{(mind.spare || rest.why !== 'locked') && <span className="text-soft"> {mind.spare ? `${mind.spare} answers in its place. It is asked again in ${minutes(rest.seconds)}.` : 'It is asked again with your next request.'}</span>}</p>
          <Button small disabled={asking} onClick={() => void again()}>{asking ? 'Asking' : rest.why === 'locked' ? 'Ask me again' : 'Try again'}</Button>
        </div>
      )}
      <p className={cx('flex items-start gap-2 border-t border-line pt-3.5 text-body text-pretty', stays ? 'text-soft' : 'text-amber')}>
        {stays ? <CloudOff size={15} className="mt-1 shrink-0" aria-hidden /> : <KeyRound size={15} className="mt-1 shrink-0" aria-hidden />}
        {provider === 'none' ? 'Nothing leaves this computer.' : stays ? `${mind.label}. ${mind.ready ? 'Ready, and nothing leaves this computer.' : 'Not ready yet.'}` : `What you ask, and what NEXUS reads to carry it out (files, pages, e-mails, the output of commands, the name of the window in front), is sent to ${service}. Passwords and keys are removed first.`}
      </p>
      {online && <Service key={provider} provider={provider} mind={mind} saved={saved} tried={tried} onTried={setTried} />}
      {provider !== 'none' && <Here mind={mind} name={saved.name} standing={online} />}
    </Card>
  )
}
