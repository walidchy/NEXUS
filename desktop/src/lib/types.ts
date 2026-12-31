/** What the service sends. Kept beside `backend/nexus/api`, which is the source of truth. */

export const PHASES = [
  'idle', 'listening', 'understanding', 'planning', 'awaiting_approval', 'executing', 'verifying', 'completed', 'failed',
] as const
export type Phase = (typeof PHASES)[number]
export type Risk = 'read_only' | 'low' | 'sensitive' | 'destructive' | 'prohibited'
export type StepState =
  | 'pending' | 'waiting' | 'running' | 'verifying' | 'done' | 'already' | 'failed' | 'refused' | 'blocked' | 'cancelled' | 'undone'
export type PlanState = 'planned' | 'waiting' | 'running' | 'completed' | 'failed' | 'cancelled' | 'interrupted'
export type Choice = 'once' | 'hour' | 'always' | 'refuse'
export type Language = 'en' | 'fr' | 'ary'

export interface Evidence { ok: boolean; label: string; detail: string; took_ms: number }

export interface Step {
  id: string
  tool: string
  title: string
  needs: string[]
  risk: Risk
  scope_label: string
  /** What the tool was given. An e-mail is shown from it, whole, before the yes. */
  params: Record<string, unknown>
  fingerprint: string
  decision: 'allow' | 'ask' | 'deny'
  reason: string
  rememberable: boolean
  /** What a yes for the whole task covers beside this step, and the folder it stays in. Empty when it is asked for itself. */
  spreads: '' | 'files' | 'commands'
  within: string
  allowed: boolean
  state: StepState
  attempts: number
  summary: string
  error: string | null
  hint: string | null
  evidence: Evidence[]
  undoable: boolean
  started_at: string | null
  finished_at: string | null
}

export interface Plan {
  id: string
  conversation: string
  request: string
  language: Language
  origin: { channel: 'typed' | 'voice' | 'automation' | 'phone'; by: 'grammar' | 'model'; automation: string | null }
  state: PlanState
  steps: Step[]
  unclear: Unclear[]
  reply: string
  created_at: string
  finished_at: string | null
}

export interface Unclear {
  source: string
  reason: string
  options: { kind: string; id: string; label: string }[]
  detail: string
}

export interface Passage {
  id: number
  path: string
  title: string
  heading: string
  page: number | null
  first_line: number | null
  last_line: number | null
  excerpt: { text: string; words: string[] }
}

export interface Message {
  id: string
  conversation: string
  role: 'user' | 'nexus'
  text: string
  language: Language
  channel: 'typed' | 'voice' | 'phone'
  data: {
    /** The name of the phone it was written on. */
    device?: string
    plan?: string
    unclear?: Unclear[]
    suggestion?: string
    sources?: Passage[]
    by?: string
    /** Why somebody else than usual answers, said once. And the model to get when nobody could. */
    notice?: string
    offer?: string
    automation?: AutomationOffer
  }
  created_at: string
}

export interface Reply { conversation: string; message: Message; plan: Plan | null; phase: Phase }

export interface Vitals {
  at: number
  cpu: number
  cores?: number[]
  memory: number
  memory_used: number
  memory_total: number
  swap: number
  disk: number
  disk_free: number
  disk_total: number
  sent: number
  received: number
  battery: number | null
  charging: boolean | null
  battery_minutes: number | null
  uptime: number
  processes: number
  /** The part of `cpu` that NEXUS takes itself. Not known at the first reading. */
  own?: number | null
}

/** Something that stands in the next twenty-four hours: what NEXUS shall remind of, do, or what a calendar holds. */
export interface Mark {
  at: string
  title: string
  kind: 'reminder' | 'order' | 'event'
}

export interface Process {
  pid: number
  name: string
  cpu: number
  memory: number
  memory_bytes: number
  user: string | null
  started_at: number
  count: number
  /** NEXUS itself: all of its processes are one line. */
  own: boolean
}

/** One part of NEXUS and what it takes at this moment, as a share of the whole computer. */
export interface Part { part: 'service' | 'model' | 'window'; cpu: number; memory_bytes: number; count: number }

export interface Port { port: number; address: string; pid: number | null; process: string | null; started_by_nexus: string | null }

export interface Run {
  id: string
  project: string
  role: string
  label: string
  command: string
  pid: number
  port: number | null
  state: 'running' | 'exited'
  exit_code: number | null
  started_at: string
}

export interface Task { role: string; title: string; argv: string[]; folder: string; port: number | null; source: string }

export interface Project {
  id: string
  name: string
  path: string
  summary: string
  stack: string[]
  tasks: Task[]
  needs: { service: string; port: number | null; source: string }[]
  git: { branch: string | null; changes: number; last_commit: string | null; last_commit_at: string | null }
  exists: boolean
}

/** What starts an automation and what it does. The window keeps it as it came and looks at none of it. */
export interface Workflow { name: string; summary: string; nodes: unknown[] }

export interface Automation extends Workflow {
  id: string
  enabled: boolean
  when: string[]
  next_run: string | null
  running: boolean
}

/** An order with a schedule, as it was understood. It waits for a yes. */
export interface AutomationOffer { when: string; workflow: Workflow; steps: Review['steps'] }

export interface Review {
  steps: { node: string; title: string; tool: string; risk: Risk; scope: string; fingerprint: string }[]
  problems: string[]
}

export interface Memory {
  id: string
  type: string
  content: string
  source: string
  importance: number
  pinned: boolean
  created_at: string
}

export interface Permission {
  id: string
  tool: string
  label: string
  created_at: string
  expires_at: string | null
  used_at: string | null
  uses: number
}

export interface Guardian {
  permissions: Permission[]
  tools: { name: string; risk: Risk; summary: string; enabled: boolean }[]
  audit: { entries: number }
}

export interface AuditEntry {
  seq: number
  at: string
  kind: string
  plan: string | null
  step: string | null
  body: Record<string, unknown>
  previous: string
  digest: string
}

export interface AuditCheck { intact: boolean; entries: number; head: string; broken_at: number | null; reason: string | null }

/** A copy of the database. */
export interface Backup { name: string; created_at: string; bytes: number }

export interface Notice {
  id: string
  kind: string
  title: string
  body: string
  data: Record<string, unknown>
  created_at: string
  due_at: string | null
  read_at: string | null
}

export interface Download {
  id: string
  kind: 'mind' | 'ears' | 'voice'
  name: string
  detail: string
  licence: string
  bytes: number
  missing: number
  state: 'absent' | 'downloading' | 'unpacking' | 'ready' | 'failed'
  done: number
  total: number
  error: string | null
}

/** The mailbox, the calendars and the city that are connected. Nothing secret comes back from the service. */
export interface Day {
  mail: { address: string; ready: boolean }
  calendars: { id: string; name: string }[]
  place: string
}

export interface Settings {
  interface: { reply_in: 'auto' | Language; name: string }
  model: { provider: 'none' | 'local' | 'ollama' | 'claude' | 'openai' | 'gemini' | 'service'; url: string; name: string; embedder: string; stand_in: boolean }
  voice: {
    microphone: boolean
    speak: boolean
    wake_word: boolean
    phrases: WakePhrase[]
    claps: boolean
    greeting: boolean
    chime: boolean
    device: string
    speed: number
    volume: number
    speaker: string
    /** What the user speaks. Darija has a hearing of its own, which reads the French and English words in it too. */
    hears: Hears
    /** The window that comes when NEXUS is called by its name or with claps. */
    shows: 'small' | 'full'
  }
  day: { mail: string; mail_server: string; calendars: { id: string; name: string }[]; place: { name: string; latitude: number; longitude: number } }
  alerts: { enabled: boolean }
  /** Days a conversation is kept after its last word. 0 keeps it until it is deleted. */
  retention: { conversations_days: number }
  editor: string
  project_roots: string[]
  file_roots: string[]
  vision: boolean
  desktop_control: boolean
  /** For a trial of the voice: until this moment, at most a day ahead, the words NEXUS hears are written to its log. */
  keep_heard_until: string
  automations_paused: boolean
  /** How much is done without asking first: every change is asked, only what cannot be undone, or nothing. */
  trust: 'full' | 'ask' | 'read'
  /** Whether that choice was ever made. Somebody who never made it is offered it once, where NEXUS asks. */
  trust_chosen: boolean
  shortcut: string
  /** The emergency stop, from any application. */
  stop_shortcut: string
  start_with_system: boolean
}

/** Where an update stands. */
export interface Update {
  current: string
  state: 'unknown' | 'current' | 'available' | 'downloading' | 'ready' | 'failed'
  latest: string
  notes: string
  published_at: string
  page: string
  bytes: number
  done: number
  sha256: string
  problem: string
  checked_at: string
}

/** A phone that was paired at the desk. `orders` is whether it may give any, and not only watch. */
/** What a phone may do besides watching. Without `order` there is nothing else. */
export type PhoneMay = 'order' | 'power' | 'files'
export interface PhoneRow { id: string; name: string; paired_at: string; seen_at: string | null; connected: boolean; may: PhoneMay[] }

/** Phone Link: whether a phone can reach NEXUS, where, and who is paired. */
export interface PhoneLink {
  /** Goes up with every change, so the older of two answers is recognised. */
  revision: number
  enabled: boolean
  state: 'off' | 'on' | 'no_network' | 'public' | 'elsewhere' | 'port' | 'identity' | 'locked'
  problem: string
  address: string | null
  port: number
  card: string | null
  /** The network is recognised by its router, and not only by its range of addresses. */
  exact: boolean
  fingerprint: string | null
  /** False when the key lasts only until NEXUS closes. */
  kept: boolean
  phones: PhoneRow[]
  welcome: { page: string; seconds: number } | null
  pairing: {
    state: 'open' | 'asked' | 'paired' | 'refused' | 'closed'
    page: string
    code: string
    seconds: number
    tries: number
    request: { name: string; address: string; digits: string } | null
  } | null
}

export type PartState = 'ok' | 'warn' | 'bad' | 'off'

/** What `/diagnostics` answers. */
/** The middle value and the one only one in twenty is slower than, in milliseconds. */
export interface Spread { p50: number; p95: number; n: number }

/** What the flight recorder of the voice counted in the last seven days. */
export interface VoiceReport {
  /** Until when the words are written down too. Empty when they are not. */
  kept_until: string
  hours: { resting: number; awake: number }
  calls: { all: number; phrase: number; claps: number; dropped: number; with_request: number; without_request: number; without_request_per_hour: number | null }
  windows: number
  spoken: number
  heard: { sentences: number; seconds: number; paused: number; to_nexus: number; why: Record<string, number> }
  latency_ms: Record<'call_to_window' | 'call_to_sound' | 'speech_end_to_text' | 'speech_end_to_reply' | 'speech_end_to_voice', Spread | null>
  rest: { readings: number; cpu: number | null; cpu_max: number | null; memory_mb: number | null }
}

export interface Hardware {
  system: string
  processor: string
  cores: number | null
  threads: number | null
  memory_gb: number
  graphics: { name: string; memory_gb: number | null }[]
  sound: { available: boolean; microphone?: { name: string; rate: number; latency_ms: number } | null; loudspeaker?: { name: string; rate: number; latency_ms: number } | null }
}

export type StageId = 'ending' | 'reading' | 'thinking' | 'voice'
/** Where the time of the last answers went, and who is to blame for it. */
export interface Timing {
  turns: number
  stages: { id: StageId; ms: number }[]
  total_ms: number
  /** Who thinks, when that is a service. */
  service: string
  journey_ms: number | null
  lost: number
  busy: number | null
  why: 'unknown' | 'line' | 'computer' | 'itself' | 'service' | 'fine'
  text: string
}

export interface Diagnosis {
  timing: Timing | null
  hardware: Hardware
  processes: { service: number; window: number; model: number }
  voice: VoiceReport
  at: string
  version: string
  system: string
  uptime_seconds: number
  parts: { id: string; name: string; state: PartState; detail: string }[]
  last: {
    request: string
    state: PlanState
    reply: string
    by: 'grammar' | 'model'
    channel: 'typed' | 'voice' | 'automation' | 'phone'
    created_at: string
    finished_at: string | null
    /** `checked` is true when the step was looked at again after it ran. */
    steps: { title: string; tool: string; state: StepState; checked: boolean }[]
  } | null
  errors: { at: string; level: string; source: string; message: string }[]
  usage: { cpu: number; memory: number; memory_used: number; memory_total: number; nexus_cpu: number; nexus_memory: number; busiest: { name: string; cpu: number; own: boolean }[] }
}

export type Hears = 'european' | 'darija'
export type WakePhrase = 'hey_jarvis' | 'wake_up_jarvis' | 'fi9_jarvis' | 'hey_nexus'
export type VoiceMode = 'off' | 'sleeping' | 'listening' | 'hearing' | 'thinking' | 'speaking' | 'error'

/** NEXUS when nobody touches it: what the service hears, says and waits for. */
export interface Assistant {
  mode: VoiceMode
  by: 'phrase' | 'claps' | 'shortcut' | 'button' | ''
  phrase: string
  heard: string
  said: string
  language: string
  conversation: string | null
  asking: string | null
  problem: string
  /** Whether sound reaches NEXUS at all. */
  microphone: boolean
  /** The conversation does not end by itself: only “go to sleep” ends it. */
  staying: boolean
  /** It knows the voice it belongs to. */
  knows_you?: boolean
  /** It is learning that voice now. */
  lesson?: Lesson | null
}

/** “Learn my voice”: the sentence to read aloud now, and why the last one has to be read again. */
export interface Lesson { state: 'getting' | 'listening' | 'reading'; sentence: string; step: number; of: number; problem: string }

/** What a trial of the wake phrases and the claps has counted so far. */
export interface Trial { phrases: Partial<Record<WakePhrase, number>>; claps: number; missed: Missed; seconds: number; loudest: number; quietest: number }
/** What spoke against the last two sounds that were nearly two claps. */
export type Missed = 'unlike' | 'apart' | 'before' | 'between' | 'after' | 'room' | ''

export type Why = 'credit' | 'key' | 'locked' | 'busy' | 'offline' | 'request' | 'other'

/** What came back when a service was asked one tiny question. */
export interface Tried { works: boolean; why: Why | ''; problem: string; label: string }

export interface Mind {
  provider: Settings['model']['provider']
  label: string
  private: boolean
  ready: boolean
  awake: boolean | null
  /** The services that have a key, and whether the chosen one has. The keys themselves are never told. */
  keys: string[]
  key_saved: boolean
  /** The chosen service could not answer: why, in its own words, and for how many seconds it is left alone. */
  resting: { why: Why; problem: string; seconds: number } | null
  /** The model on this computer that answers in its place. */
  spare: string | null
  /** The built-in model that fits this computer, chosen from its memory. */
  suited: { pack: string; context: number; why: string }
  /** The one to get instead, for somebody who has a model of an earlier NEXUS. */
  better: { pack: string; bytes: number } | null
}

export interface VoiceStatus {
  available: boolean
  ears: boolean
  voice: boolean
  /** The service has a microphone and a loudspeaker of its own, so it works with the window closed. */
  native?: boolean
  people: Person[]
}

/** One of the voices. `pack` is the part of the program that he comes with. */
export interface Person { id: string; name: string; kind: 'woman' | 'man'; pitch: number; pack: string; accent: string }

/** Something that macOS asks its user before a program may do it. */
/** One thing that macOS asks its user about NEXUS. `called` is its word for it, `some` a yes for a few programs only, and with
 *  `by_hand` macOS does not ask: the user adds NEXUS to a list. */
export interface Allowance { id: 'microphone' | 'accessibility' | 'screen'; given: boolean; called: string; some: boolean; by_hand: boolean }

export interface MachineFacts { host: string; system: string; processor: string; cores: number; threads: number; memory: number }

export interface State {
  version: string
  phase: Phase
  machine: MachineFacts
  vitals: Vitals
  plans: Plan[]
  runs: Run[]
  settings: Settings
  mind: Mind
  voice: VoiceStatus
  assistant?: Assistant
  phone?: PhoneLink
  notifications: Notice[]
  first_run: boolean
}

export interface Chat { id: string; title: string; updated_at: string; messages: number }

/** Every live event and what it carries. */
export interface Events {
  'phase.changed': { phase: Phase; plan?: string }
  'plan.changed': Plan
  'plan.finished': Plan
  'message.added': Message
  /** `again` takes back what was written so far: it was a thought on the way to a tool, not the answer. The answer
   * begins again with `text`. */
  'answer.piece': { conversation: string; text: string; again?: boolean }
  'run.started': Run
  'run.exited': Run
  'run.output': { id: string; lines: string[] }
  'machine.vitals': Vitals
  'machine.alert': { reading: 'cpu' | 'memory' | 'disk' | 'battery'; value: number }
  'machine.recovered': Events['machine.alert']
  notification: Notice
  'reminders.changed': object
  'knowledge.progress': object
  'downloads.progress': Pick<Download, 'state' | 'done' | 'total' | 'error'> & { pack: string }
  'downloads.changed': { pack: string }
  'automations.changed': object
  'automation.started': { id: string; run: string; cause: string; name: string }
  'automation.progress': { run: string; nodes: Record<string, { state: string; detail?: string }>; state: string }
  'automation.finished': { id: string; run: string; state: string; error: string | null; name: string }
  'settings.changed': Settings
  'mind.changed': object
  'data.restored': object
  'vision.capture': { active: boolean }
  'update.changed': Update
  'voice.changed': Assistant
  /** Sixteen bands from 0 to 99, one row every 40 ms. */
  'voice.heard': { levels: number[][] }
  'voice.said': { seconds: number; levels: number[][]; after?: number }
  'voice.trial': Trial
  'phone.changed': PhoneLink
}
export type LiveEvent = { [Type in keyof Events]: { type: Type; at: string; data: Events[Type] } }[keyof Events]
