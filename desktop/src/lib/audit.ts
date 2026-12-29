/** The sealed log in words: what each kind of entry is called, and the one detail worth showing beside it. */

import { LEVELS } from '@/components/Trust'
import { allowed } from '@/lib/phone'

const NAMES: Record<string, string> = { claude: 'Claude', openai: 'OpenAI', gemini: 'Gemini', ollama: 'Ollama' }

/** Every kind the service writes. `tests/audit.test.ts` reads the service to make sure none is missing. */
export const KINDS: Record<string, string> = {
  'plan.created': 'Plan made', 'plan.cancelled': 'Plan cancelled', 'task.finished': 'Task finished',
  'permission.granted': 'You allowed', 'permission.refused': 'You refused', 'permission.revoked': 'Permission removed',
  'step.started': 'Started', 'step.done': 'Done', 'step.already': 'Already so', 'step.failed': 'Failed', 'step.denied': 'Blocked by a rule',
  'step.refused': 'Refused', 'step.blocked': 'Not started', 'step.cancelled': 'Cancelled', 'step.undone': 'Undone',
  'emergency.stop': 'Everything stopped', 'nexus.recovered': 'Found unfinished after a restart',
  'projects.scanned': 'Looked for projects', 'projects.found': 'Projects of your code editor', 'project.edited': 'Command of a project changed', 'knowledge.folder_added': 'Folder added to the library',
  'automation.enabled': 'Automation turned on', 'tool.enabled': 'Tool turned on', 'tool.disabled': 'Tool turned off',
  'settings.trust': 'Permissions changed', 'settings.microphone': 'Microphone', 'settings.vision': 'Screen reading',
  'settings.desktop_control': 'Desktop control', 'settings.automations_paused': 'Automations paused',
  'settings.keep_heard': 'Words of the voice written down',
  'voice.learned': 'Your voice learned', 'voice.forgotten': 'Your voice forgotten',
  'conversations.cleared': 'Conversations deleted', 'conversations.expired': 'Old conversations let go',
  'day.mail': 'Mailbox', 'day.calendar': 'Calendar',
  'secret.saved': 'Key saved', 'secret.removed': 'Key removed', 'mind.chosen': 'Who thinks', 'download.started': 'Download started', 'update.installed': 'Update installed',
  'phone.on': 'Phone Link turned on', 'phone.off': 'Phone Link turned off',
  'phone.certificate': 'Certificate made', 'phone.certificate.renewed': 'New certificate made',
  'phone.welcome.opened': 'Certificate page opened', 'phone.pairing.opened': 'Pairing code made',
  'phone.pairing.asked': 'A phone asked to be paired', 'phone.pairing.wrong_code': 'Wrong pairing code', 'phone.pairing.refused': 'You refused a phone',
  'phone.paired': 'Phone paired', 'phone.connected': 'Phone connected', 'phone.removed': 'Phone removed',
  'phone.allowed': 'What a phone may do', 'phone.order': 'Order from a phone', 'phone.stop': 'Stopped from a phone',
  'phone.file': 'File from a phone', 'phone.offered': 'File for a phone',
}

/** What an entry is called. A finished step is called verified only when the entry holds what was seen. */
export const named = (kind: string, body: Record<string, unknown>): string =>
  kind === 'step.done' && Array.isArray(body['evidence']) && body['evidence'].length > 0 ? 'Verified' : (KINDS[kind] ?? kind)

/** A level that older versions wrote into the log, under the name it had then. */
const ONCE: Record<string, string> = { trusted: 'Do what I ask' }

const level = (id: unknown): string => LEVELS.find((item) => item.id === id)?.name ?? ONCE[String(id)] ?? String(id)

/** The detail of an entry, in one line. The whole entry is in the export. */
export function told(kind: string, body: Record<string, unknown>): string {
  if (kind === 'mind.chosen') return `${NAMES[String(body['provider'])] ?? 'Another service'}${body['new_key'] ? ', with a new key' : ''}${body['works'] ? '' : '. It did not answer'}`
  if (kind === 'secret.removed') return NAMES[String(body['provider'])] ?? 'Another service'
  if (kind === 'settings.trust') return `${level(body['before'])}, now ${level(body['now'])}`
  if (kind === 'update.installed') return `${String(body['from'])} to ${String(body['to'])}`
  if (kind.startsWith('conversations.')) return `${String(body['count'])} with their plans`
  if (kind === 'phone.allowed') return `${String(body['name'])} may ${(Array.isArray(body['may']) && allowed(body['may'])) || 'only watch'}`
  if (kind === 'phone.file' || kind === 'phone.offered') return `${String(body['file'])}, ${String(body['name'])}`
  if (kind === 'task.finished') return `${String(body['tools'])} tools in ${(Number(body['took_ms']) / 1000).toFixed(1)} s`
  if (Array.isArray(body['command'])) return body['command'].join(' ')
  if (Array.isArray(body['projects'])) return body['projects'].join(', ')
  for (const key of ['request', 'scope', 'summary', 'error', 'name', 'tool', 'folder', 'pack', 'address', 'reason'] as const) if (typeof body[key] === 'string' && body[key]) return body[key]
  if (typeof body['enabled'] === 'boolean') return body['enabled'] ? 'Turned on' : 'Turned off'
  if (typeof body['connected'] === 'boolean') return body['connected'] ? 'Connected' : 'Disconnected'
  return ''
}
