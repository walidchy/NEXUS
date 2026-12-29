import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { KINDS, named, told } from '@/lib/audit'

/** Every Python file of the service, as one text. */
function service(folder = join(__dirname, '../../backend/nexus')): string {
  return readdirSync(folder, { withFileTypes: true })
    .map((entry) => (entry.isDirectory() ? service(join(folder, entry.name)) : entry.name.endsWith('.py') ? readFileSync(join(folder, entry.name), 'utf8') : ''))
    .join('\n')
}

describe('the sealed log, in words', () => {
  it('has a name for every kind of entry the service writes', () => {
    const source = service()
    const written = new Set([...source.matchAll(/audit\.write\(\s*"([a-z_.]+)"/g)].map((match) => match[1]!))
    // A kind chosen where it is written: one of two, or put together from a name.
    for (const match of source.matchAll(/audit\.write\(\s*"([a-z_.]+)" if [^\n]+ else "([a-z_.]+)"/g)) written.add(match[1]!).add(match[2]!)
    for (const name of ['vision', 'desktop_control', 'automations_paused']) written.add(`settings.${name}`)
    for (const state of ['done', 'already', 'failed', 'refused', 'blocked', 'cancelled']) written.add(`step.${state}`)
    // Deleted by the user, or let go by their age: one line of code writes both.
    for (const how of ['cleared', 'expired']) written.add(`conversations.${how}`)
    expect(written.size).toBeGreaterThan(35)
    expect([...written].filter((kind) => !(kind in KINDS))).toEqual([])
  })

  it('calls a finished step verified only when the entry holds what was seen', () => {
    expect(named('step.done', { tool: 'task.start', evidence: ['ok: Port 8000 answers'] })).toBe('Verified')
    expect(named('step.done', { tool: 'folder.open', evidence: [] })).toBe('Done')
    expect(named('step.failed', { tool: 'task.start', evidence: ['no: Port 8000 answers'] })).toBe('Failed')
    expect(named('a.kind.from.later', {})).toBe('a.kind.from.later')
  })

  it('says the one detail of an entry in a line', () => {
    expect(told('settings.trust', { before: 'ask', now: 'full' })).toBe('Ask before changes, now Full access')
    // An entry written before 0.5 keeps the name its level had then.
    expect(told('settings.trust', { before: 'trusted', now: 'ask' })).toBe('Do what I ask, now Ask before changes')
    expect(told('task.finished', { state: 'completed', rounds: 3, tools: 2, first_ms: 900, took_ms: 4210 })).toBe('2 tools in 4.2 s')
    expect(told('conversations.expired', { count: 4 })).toBe('4 with their plans')
    expect(told('project.edited', { project: 'p1', role: 'backend', command: ['npm', 'run', 'dev'] })).toBe('npm run dev')
    expect(told('projects.found', { projects: ['sentinel', 'shop'] })).toBe('sentinel, shop')
    expect(told('phone.paired', { phone: 'p1', name: 'Walid’s iPhone', address: '192.168.1.20' })).toBe('Walid’s iPhone')
    expect(told('phone.allowed', { phone: 'p1', name: 'Walid’s iPhone', may: ['see', 'order'] })).toBe('Walid’s iPhone may give orders')
    expect(told('phone.allowed', { phone: 'p1', name: 'Walid’s iPhone', may: ['see'] })).toBe('Walid’s iPhone may only watch')
    expect(told('phone.allowed', { phone: 'p1', name: 'Walid’s iPhone', may: ['see', 'order', 'power', 'files'] })).toBe('Walid’s iPhone may give orders, switch this computer off, and exchange files')
    expect(told('phone.file', { phone: 'p1', name: 'Walid’s iPhone', file: 'photo.jpg', size: 12 })).toBe('photo.jpg, Walid’s iPhone')
    expect(told('phone.order', { phone: 'p1', name: 'Walid’s iPhone', request: 'start the shop' })).toBe('start the shop')
    expect(told('update.installed', { from: '0.3.0', to: '0.4.0', sha256: 'abc' })).toBe('0.3.0 to 0.4.0')
    expect(told('settings.vision', { enabled: false })).toBe('Turned off')
    expect(told('phone.off', {})).toBe('')
  })
})
