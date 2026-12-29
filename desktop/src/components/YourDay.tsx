import { CalendarPlus, ExternalLink, LoaderCircle, X } from 'lucide-react'
import { type ReactNode, type SubmitEvent, useState } from 'react'
import { Button, Card, cx, FIELD, IconButton, Row, TextField } from '@/components/ui'
import { api } from '@/lib/api'
import type { Day } from '@/lib/types'
import { useLoad } from '@/lib/use'
import { attempt, explain, useStore } from '@/state/store'

type Page = 'gmail' | 'icloud' | 'yahoo' | 'google-calendar'

/** What each mail service wants, by the address. The service looks again: this only says what to type. */
const SERVICES: { is: RegExp; page?: Page; hint: string }[] = [
  { is: /@(gmail|googlemail)\.com$/i, page: 'gmail', hint: 'Not your own password: 16 letters that Google makes for one program. It needs 2-Step Verification, and you can take it back there at any time.' },
  { is: /@(icloud|me|mac)\.com$/i, page: 'icloud', hint: 'Not your own password: one that Apple makes for a single program, under Sign-In and Security, App-Specific Passwords.' },
  { is: /@(yahoo\.[a-z.]{2,6}|ymail\.com|rocketmail\.com)$/i, page: 'yahoo', hint: 'Not your own password: one that Yahoo makes for a single program, under Security.' },
]
const MICROSOFT = /@(outlook|hotmail|live|msn)\.[a-z.]{2,6}$/i
const COMPLETE = /^[^@\s]+@([^@\s]+\.[a-z]{2,})$/i

const show = (page: Page): void => void attempt(api.post(`/day/page/${page}`))

/** A form that opens where its button was. Nothing is kept until it worked once. */
function Try({ label, busy, problem, ready, onTry, onClose, children }: { label: string; busy: boolean; problem: string; ready: boolean; onTry: () => void; onClose: () => void; children: ReactNode }) {
  return (
    <form
      className="mb-3.5 grid gap-4 rounded-row border border-line-strong bg-void/40 p-4"
      onSubmit={(event: SubmitEvent) => { event.preventDefault(); onTry() }}
      onKeyDown={(event) => event.key === 'Escape' && onClose()}
    >
      {children}
      {problem && <p role="alert" className="selectable text-body text-pretty text-amber">{problem}</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" tone="main" disabled={busy || !ready}>{busy && <LoaderCircle size={16} className="animate-spin" aria-hidden />}{busy ? 'Trying it' : label}</Button>
        <Button tone="ghost" disabled={busy} onClick={onClose}>Cancel</Button>
      </div>
    </form>
  )
}

/** Sends one request, and says in the form what went wrong instead of in a corner of the window. */
function useTry(onDay: (day: Day) => void): { busy: boolean; problem: string; send: <T extends Day>(work: Promise<T>) => Promise<T | undefined>; clear: () => void } {
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const send = async <T extends Day>(work: Promise<T>): Promise<T | undefined> => {
    setBusy(true)
    setProblem('')
    try {
      const day = await work
      onDay(day)
      return day
    } catch (error) {
      setProblem(explain(error))
      return undefined
    } finally {
      setBusy(false)
    }
  }
  return { busy, problem, send, clear: () => setProblem('') }
}

function Mailbox({ mail, onDay }: { mail: Day['mail']; onDay: (day: Day) => void }) {
  const [open, setOpen] = useState(false)
  const [address, setAddress] = useState('')
  const [password, setPassword] = useState('')
  const [server, setServer] = useState('')
  const [unread, setUnread] = useState<number | null>(null)
  const { busy, problem, send, clear } = useTry(onDay)
  const service = SERVICES.find(({ is }) => is.test(address.trim()))
  const refused = MICROSOFT.test(address.trim())
  const domain = COMPLETE.exec(address.trim())?.[1]
  const own = Boolean(domain && !service && !refused)
  const close = (): void => { setOpen(false); setPassword(''); clear() }
  const connect = async (): Promise<void> => {
    const day = await send(api.put<Day & { unread: number }>('/day/mail', { address: address.trim(), password, server: own ? server.trim() : '' }))
    if (!day) return
    setUnread(day.unread)
    close()
  }
  const forget = (): void => { setUnread(null); void send(api.remove<Day>('/day/mail')) }
  if (mail.address && mail.ready) {
    return (
      <Row label="E-mail" detail={<><span className="selectable text-ink">{mail.address}</span>{unread !== null && `. It opened: ${unread === 0 ? 'nothing' : unread} unread this week.`}</>}>
        <Button small tone="ghost" disabled={busy} onClick={forget}>Disconnect</Button>
      </Row>
    )
  }
  return (
    <>
      <Row label="E-mail" detail={mail.address ? 'The password of this mailbox is gone from the store of your system. Connect it again.' : 'Read when you ask, and never marked as read. An e-mail is sent only after you have seen all of it and said yes.'}>
        {!open && <Button small onClick={() => { setAddress(mail.address); setOpen(true) }}>Connect</Button>}
      </Row>
      {open && (
        <Try label="Connect" busy={busy} problem={problem} ready={Boolean(domain && password && !refused && (!own || server.trim()))} onTry={() => void connect()} onClose={close}>
          <TextField label="Address" type="email" value={address} autoFocus onChange={(event) => setAddress(event.target.value)} />
          {refused ? (
            <p className="text-body text-pretty text-amber">Microsoft lets no other program read an Outlook or Hotmail mailbox with a password, so this one cannot be connected. Gmail, iCloud, Yahoo and most others can.</p>
          ) : (
            <>
              {own && <TextField label="Mail server" value={server} onChange={(event) => setServer(event.target.value)} placeholder={`imap.${domain}`} hint="The one your provider gives for IMAP." />}
              <div>
                <TextField label={service ? 'App password' : 'Password'} type="password" value={password} onChange={(event) => setPassword(event.target.value)} hint={`${service ? `${service.hint} ` : ''}It is kept in the password store of your system.`} />
                {service?.page && <Button small tone="ghost" icon={ExternalLink} className="mt-1.5 -ml-2.5" onClick={() => show(service.page!)}>Open the page where it is made</Button>}
              </div>
            </>
          )}
        </Try>
      )}
    </>
  )
}

function Calendars({ calendars, onDay }: { calendars: Day['calendars']; onDay: (day: Day) => void }) {
  const [open, setOpen] = useState(false)
  const [address, setAddress] = useState('')
  const { busy, problem, send, clear } = useTry(onDay)
  const close = (): void => { setOpen(false); setAddress(''); clear() }
  const connect = async (): Promise<void> => { if (await send(api.post<Day>('/day/calendars', { address: address.trim() }))) close() }
  return (
    <>
      <Row label="Calendar" detail="Read when you ask. To plan something, NEXUS opens the page of Google Calendar with everything filled in, and you press Save.">
        {!open && <Button small icon={calendars.length ? CalendarPlus : undefined} onClick={() => setOpen(true)}>{calendars.length ? 'Add another' : 'Connect'}</Button>}
      </Row>
      {calendars.length > 0 && (
        <ul className="-mt-1 mb-3.5 grid gap-1.5">
          {calendars.map(({ id, name }) => (
            <li key={id} className="flex items-center justify-between gap-3 rounded-row border border-line py-1 pr-1 pl-3.5">
              <span className="selectable min-w-0 truncate text-body">{name}</span>
              <IconButton icon={X} size={15} label={`Disconnect ${name}`} disabled={busy} onClick={() => void send(api.remove<Day>(`/day/calendars/${id}`))} />
            </li>
          ))}
        </ul>
      )}
      {open && (
        <Try label="Connect" busy={busy} problem={problem} ready={Boolean(address.trim())} onTry={() => void connect()} onClose={close}>
          <div>
            <TextField label="Secret address in iCal format" type="password" autoFocus value={address} onChange={(event) => setAddress(event.target.value)} hint="In Google Calendar: Settings, your calendar on the left, Integrate calendar. The last address there. Whoever has it can read the calendar, so it is kept in the password store of your system." />
            <Button small tone="ghost" icon={ExternalLink} className="mt-1.5 -ml-2.5" onClick={() => show('google-calendar')}>Open the settings of Google Calendar</Button>
          </div>
        </Try>
      )}
    </>
  )
}

function City({ place, onDay }: { place: string; onDay: (day: Day) => void }) {
  const [name, setName] = useState(place)
  const [from, setFrom] = useState(place)
  const { busy, problem, send } = useTry(onDay)
  if (from !== place) {
    setFrom(place)
    setName(place)
  }
  const save = (): void => { if (name.trim() !== place) void send(api.put<Day>('/day/place', { name: name.trim() })) }
  return (
    <Row label="City" detail={problem ? <span role="alert" className="text-amber">{problem}</span> : 'Whose weather is meant when you name none. The forecast comes from Open-Meteo.com.'}>
      <input value={name} disabled={busy} onChange={(event) => setName(event.target.value)} onBlur={save} onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()} aria-label="City" maxLength={80} className={cx(FIELD, 'w-64')} />
    </Row>
  )
}

/** The mailbox, the calendars and the city. Each is tried before it is kept, and looked at only when somebody asks. */
export function YourDay() {
  // A city that was named in a question is kept by the service, so the settings say when to look again.
  const chosen = useStore((state) => JSON.stringify(state.settings?.day))
  const [found, reload] = useLoad(() => api.get<Day>('/day'), 'day', chosen)
  if (found.state !== 'ready') return null
  const { mail, calendars, place } = found.data
  return (
    <Card title="Your day">
      <p className="max-w-read text-note text-pretty text-soft">For “any new mail?”, “what do I have tomorrow?”, “what's the weather?” and “brief me”. NEXUS looks when you ask, and never by itself.</p>
      <div className="mt-1.5 divide-y divide-line">
        <div><Mailbox mail={mail} onDay={reload} /></div>
        <div><Calendars calendars={calendars} onDay={reload} /></div>
        <div><City place={place} onDay={reload} /></div>
      </div>
    </Card>
  )
}
