import { act, fireEvent, render, screen } from '@testing-library/react'
import { MotionGlobalConfig } from 'motion/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Assistant } from '@/lib/types'
import { Overlay, rest, shownText } from '@/overlay/Overlay'
import { small } from '@/overlay/window'
import { receive, useStore } from '@/state/store'
import { message, plan, step } from './samples'

vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))
vi.mock('@/core/Core', () => ({ Core: () => null }))
// The window is given its state by the test, and not by a service that is not there.
vi.mock('@/state/store', async (original) => ({ ...(await original<typeof import('@/state/store')>()), start: vi.fn(), stop: vi.fn() }))

const assistant = (mode: Assistant['mode'], more: Partial<Assistant> = {}): Assistant => ({
  mode, by: 'phrase', phrase: 'hey_jarvis', heard: '', said: '', language: 'en', conversation: null, asking: null, problem: '', microphone: mode !== 'off', staying: mode !== 'sleeping', ...more,
})
const voice = (state: Assistant): void => act(() => receive({ type: 'voice.changed', at: '', data: state }))
/** What the shell tells the page. A browser has no shell, so it is said on the window. */
const told = (word: 'called' | 'overlay' | 'dismiss', detail?: boolean): void => act(() => void dispatchEvent(new CustomEvent(`nexus:${word}`, { detail })))
const seen = (): HTMLElement => document.querySelector<HTMLElement>('[data-overlay-seen]')!
const stage = (): string | undefined => document.querySelector<HTMLElement>('[data-overlay]')?.dataset['overlay']
/** Time passes, and then the moment in which the window fades before it is hidden. */
const pass = async (ms: number): Promise<void> => {
  await act(() => vi.advanceTimersByTimeAsync(ms))
  await act(() => vi.advanceTimersByTimeAsync(0))
}
const fade = (): Promise<void> => pass(400)

describe('the small window', () => {
  let hide: ReturnType<typeof vi.spyOn>

  beforeEach(() => {
    vi.useFakeTimers()
    // What leaves the screen is gone at once: no frame is drawn here that could finish a fade.
    MotionGlobalConfig.skipAnimations = true
    hide = vi.spyOn(small, 'leave').mockResolvedValue()
    useStore.setState({ link: 'live', phase: 'idle', voice: { available: true, ears: true, voice: true, native: true, people: [] } })
    render(<Overlay />)
  })
  afterEach(() => {
    vi.useRealTimers()
    MotionGlobalConfig.skipAnimations = false
  })

  it('makes room by itself although NEXUS goes on listening', async () => {
    told('called')
    voice(assistant('speaking', { said: 'Yes, Walid?' }))
    voice(assistant('listening', { said: 'Yes, Walid?' }))
    expect(stage()).toBe('here')
    await pass(rest('Yes, Walid?') - 100)
    expect(hide).not.toHaveBeenCalled()
    await pass(100)
    await fade()
    expect(hide).toHaveBeenCalledTimes(1)
    expect(stage()).toBe('away')
  })

  it('comes back for every call, and for nothing else', async () => {
    told('called')
    voice(assistant('listening'))
    await pass(30_000)
    await fade()
    expect(stage()).toBe('away')
    voice(assistant('hearing'))
    expect(stage()).toBe('away')
    told('called')
    expect(stage()).toBe('here')
  })

  it('stays while NEXUS hears, thinks, speaks or waits for a yes', async () => {
    told('called')
    for (const busy of [assistant('hearing'), assistant('thinking', { heard: 'open chrome' }), assistant('speaking', { said: 'Done.' }), assistant('listening', { asking: 'plan_1' })]) {
      voice(busy)
      await pass(30_000)
      expect(stage()).toBe('here')
    }
    expect(hide).not.toHaveBeenCalled()
  })

  it('stays while a step waits for permission, and shows the buttons', async () => {
    told('called')
    act(() => receive({ type: 'plan.changed', at: '', data: plan([step('1', { state: 'waiting', title: 'Close Chrome' })], { state: 'waiting' }) }))
    await pass(60_000)
    expect(stage()).toBe('here')
    expect(screen.getByRole('button', { name: 'Allow once' })).toBeTruthy()
    act(() => receive({ type: 'plan.changed', at: '', data: plan([step('1', { state: 'waiting', title: 'Write a.html', spreads: 'files', within: '/home/me/shop' })], { state: 'waiting' }) }))
    expect(screen.getByRole('button', { name: 'Allow in this task' })).toBeTruthy()
  })

  it('leaves soon after “go to sleep”', async () => {
    told('called')
    voice(assistant('listening'))
    voice(assistant('sleeping'))
    told('dismiss')
    await pass(800)
    expect(stage()).toBe('here')
    await pass(200)
    await fade()
    expect(stage()).toBe('away')
    expect(hide).toHaveBeenCalledTimes(1)
  })

  it('opened by hand it waits for what is typed, and Escape sends it away', async () => {
    told('overlay')
    voice(assistant('listening'))
    await pass(60_000)
    expect(stage()).toBe('here')
    act(() => void dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })))
    await fade()
    expect(hide).toHaveBeenCalledTimes(1)
  })

  it('shows the words of a spoken answer as they are heard, and not the written answer before them', () => {
    told('called')
    act(() => receive({ type: 'message.added', at: '', data: message('m1', { role: 'user', channel: 'voice', text: 'What is consuming my RAM?' }) }))
    voice(assistant('thinking', { heard: 'What is consuming my RAM?' }))
    act(() => receive({ type: 'message.added', at: '', data: message('m2', { text: 'Memory is at 20%. python uses the most.' }) }))
    expect(screen.queryByText(/python uses the most/)).toBeNull()
    expect(screen.getByText('“What is consuming my RAM?”')).toBeTruthy()
    voice(assistant('speaking', { heard: 'What is consuming my RAM?', said: 'Memory is at 20%.' }))
    expect(screen.getByText('Memory is at 20%.')).toBeTruthy()
    voice(assistant('speaking', { heard: 'What is consuming my RAM?', said: 'Memory is at 20%. python uses the most.' }))
    expect(screen.getByText('Memory is at 20%. python uses the most.')).toBeTruthy()
  })

  it('shows a typed answer at once, also while NEXUS listens', () => {
    told('called')
    voice(assistant('listening', { said: 'Yes, Walid?' }))
    act(() => receive({ type: 'message.added', at: '', data: message('m1', { role: 'user', channel: 'typed', text: 'how much RAM is free?' }) }))
    act(() => receive({ type: 'message.added', at: '', data: message('m2', { text: '6.2 GB are free.' }) }))
    expect(screen.getByText('6.2 GB are free.')).toBeTruthy()
  })

  it('does not show the last answer of an old conversation when it is called', async () => {
    act(() => receive({ type: 'message.added', at: '', data: message('m0', { text: 'An answer from this morning.' }) }))
    voice(assistant('sleeping'))
    told('called')
    voice(assistant('listening'))
    await pass(1000)
    expect(screen.queryByText('An answer from this morning.')).toBeNull()
  })

  it('a window somebody holds does not leave when the talk ended by a silence', async () => {
    told('called')
    voice(assistant('listening'))
    fireEvent.pointerEnter(seen())
    voice(assistant('sleeping'))
    told('dismiss', false)
    await pass(5000)
    expect(stage()).toBe('here')
  })

  // On a real Windows the line stayed over the program after “Go to sleep”, because the mouse lay in its empty part.
  it('sent to rest it leaves, wherever the mouse lies', async () => {
    told('called')
    voice(assistant('listening'))
    fireEvent.pointerEnter(seen())
    voice(assistant('sleeping'))
    told('dismiss', true)
    await pass(1000)
    await fade()
    expect(stage()).toBe('away')
    expect(hide).toHaveBeenCalledTimes(1)
  })

  it('and stays with somebody who is in the middle of a sentence', async () => {
    told('overlay')
    const line = screen.getByRole<HTMLInputElement>('textbox')
    act(() => line.focus())
    fireEvent.change(line, { target: { value: 'remind me to' } })
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    told('dismiss', true)
    await pass(5000)
    expect(stage()).toBe('here')
  })
})

describe('the shape of the small window', () => {
  it('is what is seen of it: more at once, and less when that has gone', async () => {
    vi.useFakeTimers()
    let look = (): void => undefined
    vi.stubGlobal('ResizeObserver', class { constructor(tell: () => void) { look = tell } observe(): void { /* told by hand, below */ } disconnect(): void { /* */ } })
    const fit = vi.spyOn(small, 'fit').mockResolvedValue()
    let high = 60
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(() => high)
    render(<Overlay />)
    act(() => void dispatchEvent(new Event('resize')))
    expect(fit, 'never of no height at all').not.toHaveBeenCalled()
    look()
    await pass(0)
    expect(fit.mock.calls).toEqual([[84]])
    high = 210
    look()
    await pass(0)
    expect(fit.mock.lastCall).toEqual([234])
    high = 60
    look()
    await pass(400)
    expect(fit.mock.lastCall, 'what goes may still be seen').toEqual([234])
    await pass(100)
    expect(fit.mock.lastCall).toEqual([84])
    act(() => void dispatchEvent(new Event('resize')))
    expect(fit).toHaveBeenCalledTimes(4)
    vi.useRealTimers()
  })
})

describe('what the card says', () => {
  const thinking = assistant('thinking', { heard: 'open chrome' })
  it('is the written answer when nothing is spoken', () => {
    expect(shownText(false, thinking, 'Chrome is open.')).toEqual({ text: 'Chrome is open.', heard: false })
    expect(shownText(true, null, 'Chrome is open.')).toEqual({ text: 'Chrome is open.', heard: false })
  })
  it('is what was heard until the voice begins, and then what it says', () => {
    expect(shownText(true, thinking, 'Chrome is open.')).toEqual({ text: '“open chrome”', heard: true })
    expect(shownText(true, assistant('speaking', { heard: 'open chrome', said: 'Chrome' }), 'Chrome is open.')).toEqual({ text: 'Chrome', heard: false })
    expect(shownText(true, assistant('listening'), 'Chrome is open.')).toEqual({ text: '', heard: true })
    expect(shownText(true, assistant('hearing', { heard: 'open the' }), 'Chrome is open.')).toEqual({ text: '“open the”', heard: true })
  })
  it('stays longer for a longer answer, and never more than twenty seconds', () => {
    expect(rest('Yes?')).toBeLessThan(rest('Memory is at 20%, 6.2 GB are free. python uses the most, 1.3 GB.'))
    expect(rest('x'.repeat(5000))).toBe(20_000)
  })
})
