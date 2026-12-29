import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AFTER_THE_VOICE, Caption, reading } from '@/components/Caption'
import type { Assistant, Message } from '@/lib/types'
import { useStore } from '@/state/store'

const TEXT = 'Hz means hertz, the unit of frequency.'
const said = (more: Partial<Message> = {}): Message =>
  ({ id: 'm1', conversation: 'c', role: 'nexus', text: TEXT, language: 'en', channel: 'voice', created_at: new Date().toISOString(), data: {}, ...more })
const voice = (mode: Assistant['mode']): void => act(() => useStore.setState({ assistant: { mode, said: '', heard: '' } as unknown as Assistant }))
const wait = (ms: number): void => act(() => { vi.advanceTimersByTime(ms) })
/** It fades from this moment on. The page that takes it away counts in pictures, which nobody draws here. */
const leaves = (): string | null => useStore.getState().read

beforeEach(() => { vi.useFakeTimers({ shouldAdvanceTime: true }) })
afterEach(() => { vi.useRealTimers() })

it('leaves a moment after the voice has said it', () => {
  useStore.setState({ messages: [said()] })
  render(<Caption />)
  voice('speaking')
  wait(60_000)
  expect(leaves()).toBeNull()
  voice('listening')
  wait(AFTER_THE_VOICE - 100)
  expect(leaves()).toBeNull()
  wait(200)
  expect(leaves()).toBe('m1')
})

it('stays as long as it takes to read when nobody says it', () => {
  useStore.setState({ messages: [said({ channel: 'typed' })] })
  render(<Caption />)
  wait(reading(TEXT) - 100)
  expect(leaves()).toBeNull()
  wait(200)
  expect(leaves()).toBe('m1')
})

it('stays while somebody is busy with it, and not because a pointer lies there', () => {
  useStore.setState({ messages: [said()] })
  render(<Caption />)
  const move = (by: number): void => {
    fireEvent(screen.getByText(TEXT), new MouseEvent('pointermove', { bubbles: true, movementX: by }))
  }
  voice('speaking')
  voice('listening')
  move(3)
  wait(AFTER_THE_VOICE + 1000)
  expect(leaves()).toBeNull()
  move(-3)
  wait(reading(TEXT) - 100)
  expect(leaves()).toBeNull()
  move(0) // the page moved, and the pointer did not
  wait(200)
  expect(leaves()).toBe('m1')
})

it('stays while it waits for a choice', () => {
  useStore.setState({ messages: [said({ data: { suggestion: 'open Chrome' } })] })
  render(<Caption />)
  wait(120_000)
  expect(screen.getByRole('button', { name: 'Yes, open Chrome' })).toBeTruthy()
})

it('stays while something of it is marked, to be copied', () => {
  useStore.setState({ messages: [said()] })
  render(<Caption />)
  getSelection()?.selectAllChildren(screen.getByText(TEXT))
  wait(60_000)
  expect(leaves()).toBeNull()
  getSelection()?.removeAllRanges()
  wait(reading(TEXT) + 100)
  expect(leaves()).toBe('m1')
})

it('makes room for the next answer', () => {
  useStore.setState({ read: 'm1', messages: [said(), said({ id: 'm2', text: 'The capital is Rabat.' })] })
  render(<Caption />)
  expect(screen.getByText('The capital is Rabat.')).toBeTruthy()
})

it('does not come back with the page, and an old one is no news', () => {
  useStore.setState({ messages: [said()], read: 'm1' })
  const { unmount } = render(<Caption />)
  expect(screen.queryByText(TEXT)).toBeNull()
  unmount()
  useStore.setState({ read: null, messages: [said({ created_at: new Date(Date.now() - 3_600_000).toISOString() })] })
  render(<Caption />)
  expect(screen.queryByText(TEXT)).toBeNull()
})
