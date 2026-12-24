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
