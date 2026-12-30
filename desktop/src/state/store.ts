import { create } from 'zustand'
import { api, ApiError, connect, forgetConnection, inTauri, socket } from '@/lib/api'
import { levels, show, silence } from '@/lib/levels'
import { shell } from '@/lib/shell'
import type {
  Assistant, Chat, Download, LiveEvent, MachineFacts, Message, Mind, Notice, Phase, PhoneLink, Plan, Reply, Run, Settings,
  State, Trial, Update, Vitals, VoiceStatus,
} from '@/lib/types'

const SCREENS = [
  'center', 'conversation', 'machine', 'projects', 'timeline', 'settings',
] as const
export type Screen = (typeof SCREENS)[number]
type Link = 'starting' | 'live' | 'lost' | 'refused'

/** Two minutes of readings, one a second. */
const HISTORY = 120
const LINES = 400

export interface Toast { id: number; text: string; tone: 'plain' | 'bad'; undo?: () => void }

interface Store {
  link: Link
  problem: string
  version: string
  screen: Screen
  detail: string
  immersive: boolean
  /** Whether the bar at the side is open. Closed, the window is the page and nothing else. */
  bar: boolean
  /** The answer whose words have left the core, because they were heard or read. */
  read: string | null
  phase: Phase
  machine: MachineFacts | null
  vitals: Vitals[]
  plans: Record<string, Plan>
  /** The plan on the command center. */
  current: string | null
  chat: string | null
  messages: Message[]
  chats: Chat[]
  piece: string
  runs: Record<string, Run>
  output: Record<string, string[]>
  settings: Settings | null
  mind: Mind | null
  voice: VoiceStatus | null
  /** The voice of the service itself. Null with a service that has none. */
  assistant: Assistant | null
  trial: Trial | null
  update: Update | null
  /** Phone Link. Null with a service that has none. */
  phone: PhoneLink | null
  notices: Notice[]
  downloads: Record<string, Partial<Download>>
  /** Goes up when a list on another screen may have changed. */
  changes: { automations: number; downloads: number; reminders: number; timeline: number }
  firstRun: boolean
  watching: boolean
  toasts: Toast[]
  sending: boolean
}

const EMPTY: Store = {
  link: 'starting',
  problem: '',
  version: '',
  screen: 'center',
  detail: '',
  immersive: false,
  bar: true,
  read: null,
  phase: 'idle',
  machine: null,
  vitals: [],
  plans: {},
  current: null,
  chat: null,
  messages: [],
  chats: [],
  piece: '',
  runs: {},
  output: {},
  settings: null,
  mind: null,
  voice: null,
  assistant: null,
  trial: null,
  update: null,
  phone: null,
  notices: [],
  downloads: {},
  changes: { automations: 0, downloads: 0, reminders: 0, timeline: 0 },
  firstRun: false,
  watching: false,
  toasts: [],
  sending: false,
}

const BAR = 'nexus.bar'
const barWasOpen = (): boolean => {
  try {
    return localStorage.getItem(BAR) !== 'closed'
  } catch {
    return true
  }
}

export const useStore = create<Store>()(() => ({ ...EMPTY, bar: barWasOpen() }))
const set = useStore.setState
const get = useStore.getState

export const reset = (): void => set(EMPTY, true)

/**
 * What the service says about Phone Link, from an answer or from the news. An answer can arrive after the news
 * of a later change, so the one with the lower number is dropped.
 */
export function seePhone(found: PhoneLink | undefined): boolean {
  if (!found) return false
  const known = get().phone
  if (!known || found.revision >= known.revision) set({ phone: found })
  return true
}

// -- moving around ---------------------------------------------------------------------------

export function open(screen: Screen, detail = ''): void {
  const hash = `#/${screen}${detail ? `/${encodeURIComponent(detail)}` : ''}`
  if (location.hash === hash) set({ screen, detail })
  else location.hash = hash
}

export function followAddress(): () => void {
  const read = (): void => {
    const [, screen = '', detail = ''] = location.hash.split('/')
    const known = SCREENS.find((name) => name === screen) ?? 'center'
    if (known !== 'center') enterImmersive(false)
    set({ screen: known, detail: decodeURIComponent(detail) })
  }
  read()
  addEventListener('hashchange', read)
  return () => removeEventListener('hashchange', read)
}

// -- telling the user ------------------------------------------------------------------------

let toastId = 0
export function toast(text: string, tone: Toast['tone'] = 'plain', undo?: () => void): void {
  const id = (toastId += 1)
  set(({ toasts }) => ({ toasts: [...toasts.slice(-2), { id, text, tone, ...(undo ? { undo } : {}) }] }))
  setTimeout(() => dismiss(id), undo ? 9000 : 5000)
}
export const dismiss = (id: number): void => set(({ toasts }) => ({ toasts: toasts.filter((item) => item.id !== id) }))

export const explain = (error: unknown): string => (error instanceof Error ? error.message : 'Something went wrong.')

/** Runs a request and says why it failed, so no button fails in silence. */
export async function attempt<T>(work: Promise<T>): Promise<T | undefined> {
  try {
    return await work
  } catch (error) {
    toast(explain(error), 'bad')
    return undefined
  }
}

// -- the live connection ---------------------------------------------------------------------

let events: WebSocket | null = null
let retry = 0
let timer: ReturnType<typeof setTimeout> | undefined

export async function start(): Promise<void> {
  clearTimeout(timer)
  try {
    await connect()
    // Events first, then the state: nothing that happens in between is lost.
    const line = await socket('/events')
    events = line
    line.onmessage = ({ data }) => receive(JSON.parse(String(data)) as LiveEvent)
    line.onopen = () => void refresh()
    line.onclose = () => {
      if (events === line) lose('NEXUS stopped answering. Trying again.')
    }
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) set({ link: 'refused', problem: error.message })
    else lose(explain(error))
  }
}

export function stop(): void {
  clearTimeout(timer)
  const line = events
  events = null
  line?.close()
}

function lose(problem: string): void {
  events = null
  retry += 1
  // The first attempts are part of starting up. After that it is a problem worth showing.
  if (get().link !== 'starting' || retry > 12) set({ link: 'lost', problem })
  if (inTauri) forgetConnection()
  timer = setTimeout(() => void start(), Math.min(5000, 250 * 1.6 ** Math.min(retry, 7)))
}

async function refresh(): Promise<void> {
  try {
    const [state, chats] = await Promise.all([api.get<State>('/state'), api.get<Chat[]>('/conversations')])
    retry = 0
    const plans = Object.fromEntries(state.plans.map((plan) => [plan.id, plan]))
    set((before) => ({
      link: 'live',
      problem: '',
      version: state.version,
      phase: state.phase,
      machine: state.machine,
      vitals: before.vitals.length ? before.vitals : [state.vitals],
      plans: { ...before.plans, ...plans },
      current: state.plans.at(-1)?.id ?? before.current,
      runs: Object.fromEntries(state.runs.map((run) => [run.id, run])),
      settings: state.settings,
      mind: state.mind,
      voice: state.voice,
      assistant: state.assistant ?? null,
      phone: state.phone ?? null,
      notices: state.notifications,
      firstRun: state.first_run,
      chats,
    }))
    const chat = get().chat ?? state.plans.at(-1)?.conversation ?? null
    if (chat) await openChat(chat)
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) set({ link: 'refused', problem: 'This address has expired. Start NEXUS again.' })
    else lose(explain(error))
  }
}

/** Somebody is in the middle of a sentence here. */
const writing = (): boolean => {
  const field = document.activeElement
  return (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) && field.value.trim() !== ''
}

const bump = (name: keyof Store['changes']): void => set(({ changes }) => ({ changes: { ...changes, [name]: changes[name] + 1 } }))

export function receive(event: LiveEvent): void {
  switch (event.type) {
    case 'phase.changed':
      set({ phase: event.data.phase })
      break
    case 'plan.changed':
    case 'plan.finished': {
      const plan = event.data
      set(({ plans, current }) => ({
        plans: { ...plans, [plan.id]: plan },
        // A plan started by an automation does not take the place of the one in front of the user.
        current: plan.origin.channel === 'automation' && current ? current : plan.id,
      }))
      if (event.type === 'plan.finished') bump('timeline')
      break
    }
    case 'message.added': {
      const message = event.data
      if (message.channel === 'phone' && message.conversation !== get().chat && !writing()) {
        // The user writes from the phone, away from this window. It shows that conversation when they come back.
        set({ chat: message.conversation, messages: [message], piece: '' })
        void openChat(message.conversation)
        void loadChats()
        break
      }
      set((state) => {
        if (state.chat && message.conversation !== state.chat) return {}
        const at = state.messages.findIndex(({ id }) => id === message.id)
        // A line that is there already comes again with another text when the user went on with the sentence it holds.
        // What was answered to its first half is gone.
        const changed = at >= 0 && state.messages[at]?.text !== message.text
        return {
          chat: message.conversation,
          messages: at < 0 ? [...state.messages, message] : changed ? [...state.messages.slice(0, at), message] : state.messages,
          ...(message.role === 'nexus' ? { piece: '' } : {}),
        }
      })
      void loadChats()
      break
    }
    case 'answer.piece':
      if (event.data.conversation === get().chat) set(({ piece }) => ({ piece: (event.data.again ? '' : piece) + event.data.text }))
      break
    case 'run.started':
    case 'run.exited':
      set(({ runs }) => ({ runs: { ...runs, [event.data.id]: event.data } }))
      break
    case 'run.output':
      set(({ output }) => ({
        output: { ...output, [event.data.id]: [...(output[event.data.id] ?? []), ...event.data.lines].slice(-LINES) },
      }))
      break
    case 'machine.vitals':
      set(({ vitals }) => ({ vitals: [...vitals, event.data].slice(-HISTORY) }))
      break
    case 'notification':
      set(({ notices }) => ({ notices: [event.data, ...notices.filter(({ id }) => id !== event.data.id)].slice(0, 50) }))
      break
    case 'reminders.changed':
      bump('reminders')
      break
    case 'downloads.progress': {
      const { pack, ...progress } = event.data
      set(({ downloads }) => ({ downloads: { ...downloads, [pack]: { ...downloads[pack], ...progress } } }))
      break
    }
    case 'downloads.changed': {
      set(({ downloads }) => ({ downloads: Object.fromEntries(Object.entries(downloads).filter(([pack]) => pack !== event.data.pack)) }))
      bump('downloads')
      void loadParts()
      break
    }
    case 'automations.changed':
    case 'automation.started':
    case 'automation.progress':
    case 'automation.finished':
      bump('automations')
      break
    case 'settings.changed':
      set({ settings: event.data })
      void loadParts()
      break
    case 'mind.changed':
      void loadParts()
      break
    case 'data.restored':
      set({ chat: null, messages: [], plans: {}, current: null })
      void refresh()
      break
    case 'vision.capture':
      set({ watching: event.data.active })
      break
    case 'update.changed':
      set({ update: event.data })
      break
    case 'voice.changed':
      set({ assistant: event.data })
      if (event.data.mode === 'off' || event.data.mode === 'sleeping') silence(levels.heard)
      break
    case 'phone.changed':
      seePhone(event.data)
      break
    case 'voice.heard':
      show(levels.heard, event.data.levels)
      break
    case 'voice.said':
      show(levels.said, event.data.levels, event.data.after)
      break
    case 'voice.trial':
      set({ trial: event.data })
      break
    case 'desktop.target':
      // The small window hears the same event. Only the main one draws.
      if (!new URLSearchParams(location.search).has('overlay')) void shell.ring(event.data)
      break
  }
}

async function loadParts(): Promise<void> {
  const state = await api.get<State>('/state').catch(() => null)
  if (state) set({ mind: state.mind, voice: state.voice })
}

const loadChats = async (): Promise<void> => {
  const chats = await api.get<Chat[]>('/conversations').catch(() => null)
  if (chats) set({ chats })
}

// -- talking to NEXUS ------------------------------------------------------------------------

export async function openChat(id: string | null): Promise<void> {
  if (!id) {
    set({ chat: null, messages: [], piece: '', current: null })
    return
  }
  const messages = await api.get<Message[]>(`/conversations/${id}`).catch(() => null)
  if (!messages) {
    set({ chat: null, messages: [] })
    return
  }
  // What was said while the lines were on their way is newer than they are.
  const last = messages.at(-1)?.created_at ?? ''
  set((state) => ({ chat: id, messages: [...messages, ...(state.chat === id ? state.messages.filter((message) => message.created_at > last) : [])], piece: '' }))
  const wanted = [...new Set(messages.map((message) => message.data.plan).filter((plan) => plan !== undefined))].slice(-12)
  const missing = wanted.filter((plan) => !get().plans[plan])
  const plans = await Promise.all(missing.map((plan) => api.get<Plan>(`/plans/${plan}`).catch(() => null)))
  set((state) => ({
    plans: { ...state.plans, ...Object.fromEntries(plans.filter((plan) => plan !== null).map((plan) => [plan.id, plan])) },
    current: wanted.at(-1) ?? state.current,
  }))
}

export async function order(text: string, channel: 'typed' | 'voice' = 'typed'): Promise<Reply | undefined> {
  const said = text.trim()
  if (!said || get().sending) return undefined
  set({ sending: true, piece: '' })
  const reply = await attempt(api.post<Reply>('/orders', { text: said, conversation: get().chat, channel }))
  if (reply) set((state) => ({ chat: reply.conversation, ...(reply.plan ? { current: state.plans[reply.plan.id] ? state.current : reply.plan.id } : {}) }))
  set({ sending: false })
  return reply
}

let warmed = 0

/** Somebody starts to type: a model on this computer loads now, so the answer does not wait for it. */
export function warm(): void {
  if (Date.now() - warmed < 60_000) return
  warmed = Date.now()
  void api.post('/mind/warm').catch(() => undefined)
}

export const cancelPlan = (id: string): Promise<unknown> => attempt(api.post(`/plans/${id}/cancel`))

export type Choice = 'once' | 'task' | 'hour' | 'always' | 'refuse'
export const answer = (plan: Plan, step: Plan['steps'][number], choice: Choice): Promise<unknown> =>
  attempt(api.post(`/plans/${plan.id}/steps/${step.id}/answer`, { choice, fingerprint: step.fingerprint }))

/** Everything stops: plans, and every program NEXUS started. */
export async function stopEverything(): Promise<void> {
  const stopped = await attempt(api.post<{ plans: number; programs: number }>('/stop'))
  if (stopped) toast(stopped.plans + stopped.programs ? 'Everything NEXUS was doing has stopped.' : 'Nothing was running.')
}

export async function change(changes: DeepPartial<Settings>): Promise<boolean> {
  const saved = await attempt(api.patch<Settings>('/settings', changes))
  if (saved) set({ settings: saved })
  return saved !== undefined
}

export type DeepPartial<T> = { [Key in keyof T]?: T[Key] extends unknown[] ? T[Key] : T[Key] extends object ? DeepPartial<T[Key]> : T[Key] }

/** Only the core and the line to write on, over the whole screen. */
export const enterImmersive = (immersive: boolean): void => {
  if (immersive !== get().immersive) void shell.fullScreen(immersive)
  set({ immersive })
  if (immersive) open('center')
}

/** The bar at the side stays the way it was left, also in the next window. */
export const showBar = (bar: boolean): void => {
  set({ bar })
  try {
    localStorage.setItem(BAR, bar ? 'open' : 'closed')
  } catch {
    // A page that may not keep anything opens with its bar the next time.
  }
}
