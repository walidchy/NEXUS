import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { CommandBar } from '@/components/CommandBar'
import type { Assistant, Mark, Phase, Plan, Settings } from '@/lib/types'
import { greeting, soon, Status } from '@/screens/Center'
import { useStore } from '@/state/store'
import { plan, step } from './samples'

const at = (hours: number, minutes = 0): Date => new Date(2026, 11, 30, hours, minutes)
const mark = (title: string, moment: Date): Mark => ({ at: moment.toISOString(), title, kind: 'reminder' })
const voice = (more: Partial<Assistant>): void => act(() => useStore.setState({ assistant: { mode: 'sleeping', heard: '', said: '', ...more } as unknown as Assistant }))
const settings = (voices: object = {}): Settings => ({ interface: { name: 'Walid' }, voice: { wake_word: false, claps: false, phrases: ['hey_jarvis'], ...voices } }) as unknown as Settings

describe('the greeting', () => {
  it('goes by the hour, and by name if there is one', () => {
    expect([3, 5, 11, 12, 17, 18, 23].map((hour) => greeting(at(hour)))).toEqual(['Good night', 'Good morning', 'Good morning', 'Good afternoon', 'Good afternoon', 'Good evening', 'Good evening'])
    expect(greeting(at(9), ' Walid ')).toBe('Good morning, Walid')
  })
})

describe('what comes soon', () => {
  it('is said within the hour, and stands on the dial before that', () => {
    expect(soon(mark('take the bread out', at(21, 25)), at(21))).toBe('Take the bread out, in 25 minutes')
    expect(soon(mark('take the bread out', at(21, 1)), at(21))).toBe('Take the bread out, now')
    expect(soon(mark('take the bread out', at(22, 30)), at(21))).toBe('')
    expect(soon(undefined, at(21))).toBe('')
  })
})

describe('the one large line', () => {
  const shows = (): string => screen.getByRole('status').textContent
  beforeEach(() => useStore.setState({ settings: settings(), phase: 'idle' }))

  it('greets while nothing is going on, and says what comes next', () => {
    render(<Status marks={[mark('call Sara', at(21, 30))]} moment={at(21)} />)
    expect(shows()).toBe('Good evening, WalidCall Sara, in 30 minutes')
  })

  it('says what was heard until there is an answer, and not after it', () => {
    render(<Status marks={[]} moment={at(21)} />)
    voice({ mode: 'listening' })
    expect(shows()).toBe('I am listening')
    voice({ mode: 'thinking', heard: 'open Chrome' })
    expect(shows()).toBe('“open Chrome”')
    voice({ mode: 'speaking', heard: 'open Chrome', said: 'Chrome is open.' })
    expect(shows()).toBe('Chrome is open.')
    // The order was done. It does not stand there as if it still had to be.
    voice({ mode: 'listening', heard: 'open Chrome', said: 'Chrome is open.' })
    expect(shows()).toBe('I am listening')
  })

  it('names the step it is at, and the one it waits for', () => {
    const steps = [step('a', { title: 'Open the file', state: 'running' }), step('b')]
    useStore.setState({ phase: 'executing', current: 'plan_1', plans: { plan_1: plan(steps) } })
    render(<Status marks={[mark('call Sara', at(21, 30))]} moment={at(21)} />)
    expect(shows()).toBe('WorkingOpen the file')
    act(() => useStore.setState({ phase: 'awaiting_approval', plans: { plan_1: plan([step('a', { title: 'Delete it', state: 'waiting' }), step('b', { state: 'waiting' })]) } }))
    expect(shows()).toBe('Waiting for youDelete it, and 1 more')
  })
})

describe('how an order ended', () => {
  const shows = (): string => screen.getByRole('status').textContent
  const ended = (more: Partial<Plan>, phase: Phase): void => useStore.setState({ settings: settings(), phase, current: 'plan_1', plans: { plan_1: plan([step('a', { title: 'Start the backend' })], { finished_at: new Date().toISOString(), ...more }) } })
  const pass = (ms: number): void => act(() => { vi.advanceTimersByTime(ms) })
  beforeEach(() => { vi.useFakeTimers() })
  afterEach(() => { vi.useRealTimers() })

  it('stands there for a moment, and then it is a greeting again', () => {
    ended({ state: 'completed' }, 'completed')
    render(<Status marks={[]} moment={at(21)} />)
    expect(shows()).toBe('DoneStart the backend')
    pass(20_100)
    expect(shows()).toBe('Good evening, Walid')
  })

  it('says where it stopped, for as long as somebody needs to come back', () => {
    ended({ state: 'failed', steps: [step('a', { title: 'Start the backend', state: 'failed' })] }, 'failed')
    render(<Status marks={[]} moment={at(21)} />)
    pass(60_000)
    expect(shows()).toBe('Not finishedStopped at: Start the backend')
    // Whoever calls now is listened to, whatever happened before.
    voice({ mode: 'listening' })
    expect(shows()).toBe('I am listening')
  })

  it('is no news in a window that opens an hour later', () => {
    ended({ state: 'completed', finished_at: new Date(Date.now() - 3_600_000).toISOString() }, 'completed')
    render(<Status marks={[]} moment={at(21)} />)
    expect(shows()).toBe('Good evening, Walid')
  })
})

describe('the line to write on', () => {
  const hint = (): string | null => screen.getByLabelText('What should NEXUS do?').getAttribute('placeholder')

  it('says how NEXUS is called, where one would write', () => {
    useStore.setState({ settings: settings({ wake_word: true, claps: true }) })
    render(<CommandBar />)
    expect(hint()).toBe('Tell NEXUS what to do')
    voice({ mode: 'sleeping' })
    expect(hint()).toBe('Say “Hey Jarvis”, clap twice, or write here')
    voice({ mode: 'listening' })
    expect(hint()).toBe('Or write it here')
  })

  it('names no way that is turned off', () => {
    useStore.setState({ settings: settings({ claps: true }) })
    render(<CommandBar />)
    voice({ mode: 'sleeping' })
    expect(hint()).toBe('Clap twice, or write here')
    act(() => useStore.setState({ settings: settings() }))
    expect(hint()).toBe('Tell NEXUS what to do')
  })
})
