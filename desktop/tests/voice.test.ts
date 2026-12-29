import { describe, expect, it, vi } from 'vitest'
import { levels } from '@/lib/levels'
import type { Assistant, LiveEvent } from '@/lib/types'
import { corePhase, isAwake } from '@/lib/voice'
import { receive, useStore } from '@/state/store'

vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))
const event = <T extends LiveEvent['type']>(type: T, data: Extract<LiveEvent, { type: T }>['data']): LiveEvent => ({ type, at: '', data }) as LiveEvent
const assistant = (mode: Assistant['mode'], more: Partial<Assistant> = {}): Assistant => ({
  mode, by: '', phrase: '', heard: '', said: '', language: 'en', conversation: null, asking: null, problem: '', microphone: mode !== 'off', staying: false, ...more,
})

describe('the voice of the service', () => {
  it('is followed by the window, word for word', () => {
    receive(event('voice.changed', assistant('hearing', { by: 'claps', heard: 'open chrome' })))
    expect(useStore.getState().assistant).toMatchObject({ mode: 'hearing', by: 'claps', heard: 'open chrome', microphone: true })
  })

  it('counts as awake only while it listens, thinks or speaks', () => {
    expect((['off', 'sleeping', 'error'] as const).map((mode) => isAwake(assistant(mode)))).toEqual([false, false, false])
    expect((['listening', 'hearing', 'thinking', 'speaking'] as const).map((mode) => isAwake(assistant(mode)))).toEqual([true, true, true, true])
    expect(isAwake(null)).toBe(false)
  })

  it('moves the core while nothing else does, and never hides a plan that is running', () => {
    expect(corePhase('idle', assistant('listening'))).toBe('listening')
    expect(corePhase('completed', assistant('hearing'))).toBe('listening')
    expect(corePhase('idle', assistant('thinking'))).toBe('understanding')
    expect(corePhase('executing', assistant('listening'))).toBe('executing')
    expect(corePhase('awaiting_approval', assistant('speaking'))).toBe('awaiting_approval')
    expect(corePhase('idle', assistant('sleeping'))).toBe('idle')
    expect(corePhase('failed', null)).toBe('failed')
  })

  it('goes silent on the core when NEXUS goes back to rest', () => {
    levels.heard.fill(0.8)
    receive(event('voice.changed', assistant('sleeping')))
    expect(Math.max(...levels.heard)).toBe(0)
  })

  it('follows an update from found to ready', () => {
    const update = { current: '0.1.0', state: 'downloading' as const, latest: '0.2.0', notes: 'Hands-free voice.', published_at: '', page: '', bytes: 100, done: 40, sha256: '', problem: '', checked_at: '' }
    receive(event('update.changed', update))
    expect(useStore.getState().update).toMatchObject({ state: 'downloading', done: 40 })
    receive(event('update.changed', { ...update, state: 'ready', done: 100, sha256: 'a'.repeat(64) }))
    expect(useStore.getState().update).toMatchObject({ state: 'ready', latest: '0.2.0' })
  })

  it('keeps the counts of a trial', () => {
    receive(event('voice.trial', { phrases: { hey_jarvis: 2 }, claps: 1, missed: '', seconds: 12.4, loudest: -18, quietest: -60 }))
    expect(useStore.getState().trial).toMatchObject({ phrases: { hey_jarvis: 2 }, claps: 1 })
  })
})
