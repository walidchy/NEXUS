import { describe, expect, it, vi } from 'vitest'
import type { LiveEvent, Vitals } from '@/lib/types'
import { receive, useStore } from '@/state/store'
import { message, plan, step } from './samples'

vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))
const event = <T extends LiveEvent['type']>(type: T, data: Extract<LiveEvent, { type: T }>['data']): LiveEvent => ({ type, at: '', data }) as LiveEvent
const now = () => useStore.getState()

describe('live events', () => {
  it('follow the phase of the service', () => {
    receive(event('phase.changed', { phase: 'awaiting_approval' }))
    expect(now().phase).toBe('awaiting_approval')
  })

  it('put a new plan in front of the user', () => {
    receive(event('plan.changed', plan([step('a')])))
    receive(event('plan.changed', plan([step('a', { state: 'done' })], { id: 'plan_2' })))
    expect(now().current).toBe('plan_2')
    expect(Object.keys(now().plans)).toEqual(['plan_1', 'plan_2'])
  })

  it('do not let an automation take the place of what the user is doing', () => {
    receive(event('plan.changed', plan([step('a')])))
    receive(event('plan.changed', plan([step('a')], { id: 'plan_auto', origin: { channel: 'automation', by: 'grammar', automation: 'auto_1' } })))
    expect(now().current).toBe('plan_1')
  })

  it('add a message once, and only to its own conversation', () => {
    receive(event('message.added', message('m1')))
    receive(event('message.added', message('m1')))
    receive(event('message.added', message('m2', { conversation: 'chat_other' })))
    expect(now().messages.map(({ id }) => id)).toEqual(['m1'])
  })

  it('put the whole sentence in the place of its first half, when the user went on with it', () => {
    const asked = message('m1', { role: 'user', text: 'what is the weather like' })
    receive(event('message.added', asked))
    receive(event('message.added', message('m2', { text: 'Where?' })))
    receive(event('message.added', asked))
    expect(now().messages).toHaveLength(2)
    receive(event('message.added', message('m1', { role: 'user', text: 'what is the weather like in Rabat' })))
    expect(now().messages.map(({ text }) => text)).toEqual(['what is the weather like in Rabat'])
  })

  it('take the window to the conversation that goes on by phone', async () => {
    receive(event('message.added', message('m1')))
    const asked = message('m2', { role: 'user', channel: 'phone', conversation: 'chat_phone', created_at: '2026-12-24T20:00:02Z' })
    const older = Promise.withResolvers<Response>()
    vi.mocked(fetch).mockImplementation((url) => (typeof url === 'string' && url.endsWith('/conversations/chat_phone') ? older.promise : Promise.reject(new Error('offline'))))
    sessionStorage.setItem('nexus', JSON.stringify({ base: 'http://127.0.0.1:1', token: 'key' }))
    receive(event('message.added', asked))
    expect(now().chat).toBe('chat_phone')
    expect(now().messages.map(({ id }) => id)).toEqual(['m2'])
    // The answer comes while the older lines are still on their way, and is not lost.
    receive(event('message.added', message('m3', { conversation: 'chat_phone', created_at: '2026-12-24T20:00:03Z' })))
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledWith(expect.stringContaining('/conversations/chat_phone'), expect.anything()))
    older.resolve(Response.json([message('m0', { conversation: 'chat_phone', created_at: '2026-12-24T20:00:01Z' }), asked]))
    await vi.waitFor(() => expect(now().messages.map(({ id }) => id)).toEqual(['m0', 'm2', 'm3']))
  })

  it('leave the window where it is while somebody writes in it', () => {
    receive(event('message.added', message('m1')))
    const field = document.body.appendChild(document.createElement('input'))
    field.value = 'I am writing'
    field.focus()
    receive(event('message.added', message('m2', { role: 'user', channel: 'phone', conversation: 'chat_phone' })))
    expect(now().chat).toBe('chat_1')
    field.remove()
  })

  it('replace the streamed answer with the finished one', () => {
    receive(event('message.added', message('m1', { role: 'user' })))
    receive(event('answer.piece', { conversation: 'chat_1', text: 'A race ' }))
    receive(event('answer.piece', { conversation: 'chat_1', text: 'condition' }))
    expect(now().piece).toBe('A race condition')
    receive(event('message.added', message('m2')))
    expect(now().piece).toBe('')
  })

  it('keep two minutes of readings and four hundred lines of output', () => {
    for (let index = 0; index < 150; index += 1) receive(event('machine.vitals', { cpu: index } as Vitals))
    expect(now().vitals).toHaveLength(120)
    expect(now().vitals.at(-1)?.cpu).toBe(149)
    receive(event('run.output', { id: 'r', lines: Array.from({ length: 500 }, (_, index) => String(index)) }))
    expect(now().output['r']).toHaveLength(400)
  })
})
