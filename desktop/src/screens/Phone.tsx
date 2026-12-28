import { Check, CircleAlert, ExternalLink, Plus, RefreshCw, ShieldCheck, Smartphone, Trash2 } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { QR } from '@/components/QR'
import { Button, Card, cx, Switch } from '@/components/ui'
import { api, call } from '@/lib/api'
import { when } from '@/lib/format'
import type { PhoneLink, PhoneMay, PhoneRow } from '@/lib/types'
import { attempt, seePhone, useStore } from '@/state/store'

const post = async (path: string, body?: unknown): Promise<boolean> => seePhone(await attempt(api.post<PhoneLink>(path, body)))
/** Taking something back answers with what is left. */
const end = async (path: string): Promise<void> => void seePhone(await attempt(call<PhoneLink>('DELETE', path)))

/** Seconds that go down by themselves between two words from the service. */
function useSeconds(seconds: number | undefined): number {
  const [until, setUntil] = useState(() => Date.now() + (seconds ?? 0) * 1000)
  const [from, setFrom] = useState(seconds)
  const [now, setNow] = useState(() => Date.now())
  if (from !== seconds) {
    setFrom(seconds)
    setUntil(Date.now() + (seconds ?? 0) * 1000)
  }
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(tick)
  }, [])
  return Math.max(0, Math.round((until - now) / 1000))
}

const clock = (seconds: number): string => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`

/** The fingerprint as a phone shows it: pairs of letters and digits, eight to a line. */
function Fingerprint({ value }: { value: string }) {
  const pairs = value.match(/../g) ?? []
  return (
    <p className="selectable num grid w-fit grid-cols-8 gap-x-2.5 gap-y-1 text-note leading-none text-ink" aria-label="Fingerprint of the certificate">
      {pairs.map((pair, place) => <span key={place} className={cx((place < 4 || place >= pairs.length - 4) && 'text-cyan')}>{pair}</span>)}
    </p>
  )
}

function Step({ number, title, children }: { number: number; title: string; children: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="num mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border border-line-strong text-micro text-soft">{number}</span>
      <div className="min-w-0 text-note text-soft"><p className="font-medium text-ink">{title}</p>{children}</div>
    </li>
  )
}

/** Step one: the phone learns to trust this computer. Once for each phone. */
function TrustStep({ phone, onNext }: { phone: PhoneLink; onNext: () => void }) {
  const left = useSeconds(phone.welcome?.seconds)
  if (!phone.welcome || !phone.fingerprint) return null
  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-start gap-6">
        <QR text={phone.welcome.page} label="Code that opens the page with the certificate" />
        <ol className="grid min-w-64 flex-1 gap-3">
          <Step number={1} title="Point the camera of the phone at this code">It opens a page of this computer. The phone has to be on the same Wi-Fi.</Step>
          <Step number={2} title="Get the certificate, and install it">On an iPhone: allow the download, then Settings, <b className="font-medium text-ink">Profile Downloaded</b>, Install.</Step>
          <Step number={3} title="Compare, then turn it on">Settings, General, About, <b className="font-medium text-ink">Certificate Trust Settings</b>. The details of the certificate must show the fingerprint below. Only then turn it on.</Step>
        </ol>
      </div>
      <div className="rounded-row border border-line bg-void/40 p-3.5">
        <p className="mb-2.5 flex items-center gap-2 text-note text-soft"><ShieldCheck size={15} className="text-cyan" aria-hidden />SHA-256 fingerprint of this computer's certificate. The phone must show the same.</p>
        <Fingerprint value={phone.fingerprint} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button tone="main" onClick={onNext}>It is trusted: next</Button>
        <Button tone="ghost" onClick={onNext}>This phone already trusts this computer</Button>
        <span className="num ml-auto text-faint" role="timer" aria-label="Time left for this page">{clock(left)}</span>
      </div>
    </div>
  )
}

/** What a phone may be allowed besides watching, and what each of it means. The later ones stand on the first. */
const MAY: { what: PhoneMay; label: string; detail: string }[] = [
  { what: 'order', label: 'give orders', detail: 'It writes to NEXUS as you do here, stops what runs, and says yes to what can be taken back. Anything else still needs a yes at this computer.' },
  { what: 'power', label: 'switch this computer off', detail: 'It puts it to sleep, restarts it or shuts it down after a second touch on the phone. What is not saved in a program is lost then.' },
]

/** One switch for each of them. Who may not give orders may only watch, so the others wait for that one. */
function Permissions({ who, may, disabled, onChange }: { who: string; may: PhoneMay[]; disabled?: boolean; onChange: (may: PhoneMay[]) => void }) {
  return (
    <>
      {MAY.map(({ what, label, detail }) => (what === 'order' || may.includes('order')) && (
        <Switch key={what} on={may.includes(what)} disabled={disabled} label={`${who} may ${label}`} detail={detail} onChange={(on) => onChange(on ? [...may, what] : what === 'order' ? [] : may.filter((one) => one !== what))} />
      ))}
    </>
  )
}

/** “It sees what NEXUS is doing, and may give orders and switch this computer off.” */
const told = (may: PhoneMay[]): string => {
  const words = MAY.filter(({ what }) => may.includes(what)).map(({ label }) => label)
  return words.length ? `It sees what NEXUS is doing, and may ${new Intl.ListFormat('en').format(words)}.` : 'It sees what NEXUS is doing, and nothing more.'
}

/** Step two: the code, and then the question that only this computer can answer. */
function PairStep({ phone, onDone }: { phone: PhoneLink; onDone: () => void }) {
  const pairing = phone.pairing
  const left = useSeconds(pairing?.seconds)
  const [busy, setBusy] = useState(false)
  const [may, setMay] = useState<PhoneMay[]>(['order'])
  if (!pairing) return null
  const answer = async (yes: boolean): Promise<void> => {
    setBusy(true)
    await post('/phone/pairing/answer', { yes, may: yes ? may : [] })
    setBusy(false)
  }
  const again = <Button icon={RefreshCw} onClick={() => void post('/phone/pairing')}>A new code</Button>
  if (pairing.state === 'paired') {
    return (
      <div className="grid gap-3" role="status">
        <p className="flex items-center gap-2 text-body text-cyan"><Check size={16} aria-hidden />{pairing.request?.name ?? 'The phone'} is paired. {told(may)}</p>
        <p className="text-note text-soft">You can change that below, or remove the phone at any moment. From then on its key is worth nothing.</p>
        <div><Button tone="main" onClick={onDone}>Done</Button></div>
      </div>
    )
  }
  if (pairing.state === 'asked' && pairing.request) {
    return (
      <div className="grid gap-4" role="alertdialog" aria-label="A phone asks to be paired">
        <p className="text-body"><b className="font-semibold">{pairing.request.name}</b> gave the code and asks to be paired. <span className="num text-faint">{pairing.request.address}</span></p>
        <div className="flex flex-wrap items-center gap-5">
          <output className="figure rounded-row border border-line-strong bg-void/50 px-5 py-3.5 tracking-widest text-cyan" aria-label="Six digits to compare">{pairing.request.digits.slice(0, 3)} {pairing.request.digits.slice(3)}</output>
          <p className="max-w-brief text-note text-soft">The phone shows six digits too. Say yes <b className="font-medium text-ink">only if they are these</b>. If the phone shows other digits, or none, somebody else used the code: refuse.</p>
        </div>
        <div className="border-y border-line"><Permissions who="It" may={may} disabled={busy} onChange={setMay} /></div>
        <div className="flex flex-wrap items-center gap-2">
          <Button tone="main" disabled={busy} onClick={() => void answer(true)}>They are the same: pair it</Button>
          <Button tone="bad" disabled={busy} onClick={() => void answer(false)}>Refuse</Button>
          <span className="num ml-auto text-faint" role="timer" aria-label="Time left to answer">{clock(left)}</span>
        </div>
      </div>
    )
  }
  if (pairing.state !== 'open' || left === 0) {
    return (
      <div className="grid gap-3" role="status">
        <p className="flex items-center gap-2 text-body text-amber"><CircleAlert size={16} aria-hidden />{pairing.state === 'refused' ? 'You refused that phone. Nothing was paired.' : pairing.tries === 0 ? 'Five wrong codes were tried, so this code was closed.' : 'This code is no longer good.'}</p>
        <div>{again}</div>
      </div>
    )
  }
  return (
    <div className="flex flex-wrap items-start gap-6">
      <QR text={pairing.page} label="Code that opens NEXUS on the phone" />
      <div className="grid min-w-64 flex-1 gap-3">
        <p className="text-note text-soft">Point the camera of the phone at this code. On the page that opens, the code below is already filled in. From the Home Screen, type it.</p>
        <p className="selectable figure w-fit rounded-row border border-line-strong bg-void/50 px-4 py-3 tracking-widest" aria-label="Code to type on the phone">{pairing.code}</p>
        <p className="text-note text-soft">It counts once, for <span className="num text-ink" role="timer" aria-label="Time left for this code">{clock(left)}</span>. {pairing.tries < 5 && <span className="text-amber">{5 - pairing.tries} wrong {pairing.tries === 4 ? 'code was' : 'codes were'} tried. </span>}Nothing is paired until you have said yes here.</p>
        <div>{again}</div>
      </div>
    </div>
  )
}

function Row({ row }: { row: PhoneRow }) {
  const [sure, setSure] = useState(false)
  const allow = async (may: PhoneMay[]): Promise<void> => void seePhone(await attempt(api.patch<PhoneLink>(`/phone/phones/${row.id}`, { may })))
  return (
    <li className="border-t border-line pt-3 first:border-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Smartphone size={17} className={row.connected ? 'text-cyan' : 'text-faint'} aria-hidden />
        <div className="min-w-40 flex-1">
          <p className="text-body font-medium">{row.name}</p>
          <p className="text-note text-soft">{row.connected ? <span className="text-cyan">Watching now</span> : row.seen_at ? `Last seen ${when(row.seen_at)}` : 'Not seen yet'}. Paired {when(row.paired_at)}. {told(row.may)}</p>
        </div>
        {sure ? (
          <span className="flex items-center gap-2 text-body">Remove it? <Button small tone="bad" onClick={() => void attempt(api.remove(`/phone/phones/${row.id}`))}>Remove</Button><Button small tone="ghost" onClick={() => setSure(false)}>Keep</Button></span>
        ) : <Button small tone="ghost" icon={Trash2} onClick={() => setSure(true)}>Remove</Button>}
      </div>
      <div className="sm:pl-8.5"><Permissions who={row.name} may={row.may} onChange={(may) => void allow(may)} /></div>
    </li>
  )
}

/** Phone Link: one door on the home network, off until it is turned on here. */
export default function Phone() {
  const phone = useStore((state) => state.phone)
  const [adding, setAdding] = useState<'trust' | 'pair' | null>(null)
  const [busy, setBusy] = useState(false)
  const [renewing, setRenewing] = useState(false)
  useEffect(() => {
    void api.get<PhoneLink>('/phone').then(seePhone).catch(() => undefined)
    // Leaving the page takes the code and the certificate page back: nothing waits for a phone unseen.
    return () => {
      void api.remove('/phone/pairing').catch(() => undefined)
      void api.remove('/phone/welcome').catch(() => undefined)
    }
  }, [])
  if (!phone) return <Card><p className="text-body text-soft">This version of the service has no Phone Link.</p></Card>
  const on = phone.state === 'on'
  const turn = async (wanted: boolean): Promise<void> => {
    setBusy(true)
    setAdding(null)
    await post(wanted ? '/phone/on' : '/phone/off')
    setBusy(false)
  }
  const begin = async (): Promise<void> => {
    if (await post('/phone/welcome')) setAdding('trust')
  }
  const pair = async (): Promise<void> => {
    await end('/phone/welcome')
    if (await post('/phone/pairing')) setAdding('pair')
  }
  const done = async (): Promise<void> => {
    setAdding(null)
    await end('/phone/pairing')
    await end('/phone/welcome')
  }
  return (
    <div className="grid gap-4">
      <Card>
        <Switch
          on={phone.enabled}
          disabled={busy}
          label="Let a phone on this network reach NEXUS"
          detail="Off, nothing of NEXUS listens on the network. On, one door opens on this network only, for phones you have paired at this computer. A paired phone sees what NEXUS is doing, and gives orders if you let it."
          onChange={(wanted) => void turn(wanted)}
        />
        <div className="border-t border-line pt-3.5 text-note" role="status" aria-live="polite" data-phone={phone.state}>
          {!phone.enabled && <p className="text-soft">The first time, Windows asks whether NEXUS may be reached from your network. Say yes for private networks: without it a phone finds nothing.</p>}
          {on && <p className="flex flex-wrap items-center gap-x-2 text-soft"><span className="size-1.5 rounded-full bg-cyan" aria-hidden />Open at <span className="num text-ink">{phone.address}</span> on {phone.card}, and only on this network{phone.exact ? '' : ', which NEXUS knows by its addresses only'}. Anywhere else it stays closed.</p>}
          {phone.enabled && !on && (
            <div className="flex flex-wrap items-center gap-3">
              <p className="flex items-center gap-2 text-amber"><CircleAlert size={15} aria-hidden />{phone.problem}</p>
              {phone.state === 'elsewhere' && <Button small disabled={busy} onClick={() => void turn(true)}>Use it on this network</Button>}
              {phone.state === 'public' && <Button small icon={ExternalLink} onClick={() => void attempt(api.post('/phone/network'))}>Open that page in Windows</Button>}
            </div>
          )}
          {!phone.kept && phone.fingerprint && <p className="mt-2 text-amber">This computer has no credential store that NEXUS can use, so the key of the certificate lasts until NEXUS closes. After that every phone has to trust this computer again.</p>}
        </div>
      </Card>

      {(on || phone.phones.length > 0) && (
        <Card title="Phones" aside={on && !adding ? <Button small icon={Plus} onClick={() => void begin()}>Add a phone</Button> : undefined}>
          {phone.phones.length === 0 && !adding && <p className="text-body text-soft">No phone is paired. Add one: it takes two codes and a yes at this computer.</p>}
          {phone.phones.length > 0 && <ul>{phone.phones.map((row) => <Row key={row.id} row={row} />)}</ul>}
          {adding && on && (
            <div className={cx('grid gap-4', phone.phones.length > 0 && 'mt-3 border-t border-line pt-4')}>
              <div className="flex items-center justify-between gap-3">
                <h3 className="text-body font-semibold">{adding === 'trust' ? 'Step 1 of 2: the phone learns to trust this computer' : 'Step 2 of 2: pair the phone'}</h3>
                <Button small tone="ghost" onClick={() => void done()}>Cancel</Button>
              </div>
              {adding === 'trust' ? <TrustStep phone={phone} onNext={() => void pair()} /> : <PairStep phone={phone} onDone={() => void done()} />}
            </div>
          )}
        </Card>
      )}

      {phone.fingerprint && (
        <Card title="Certificate">
          <p className="max-w-read pt-1 text-note text-pretty text-soft">A phone trusts this computer through a certificate that NEXUS made here. It can only vouch for this computer on a home or office network, never for a website. A lost phone is simply removed above. Make a new certificate only if somebody may have copied the key from this computer, or if the key is gone.</p>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-body">
            {renewing ? (
              <>
                <span>Every phone has to trust this computer again, and to be paired again. Make a new certificate?</span>
                <Button small tone="bad" disabled={busy} onClick={() => { setRenewing(false); setAdding(null); void post('/phone/certificate', { confirmed: true }) }}>Make a new one</Button>
                <Button small tone="ghost" onClick={() => setRenewing(false)}>Keep this one</Button>
              </>
            ) : <Button small onClick={() => setRenewing(true)}>Make a new certificate…</Button>}
          </div>
        </Card>
      )}
    </div>
  )
}
