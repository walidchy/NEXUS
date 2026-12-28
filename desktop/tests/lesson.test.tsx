import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MotionGlobalConfig } from 'motion/react'
import { afterAll, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MyVoice, VoiceLine } from '@/components/Voice'
import { api } from '@/lib/api'
import type { Assistant, Lesson, Settings } from '@/lib/types'
import { useStore } from '@/state/store'

const assistant = (mode: Assistant['mode'], more: Partial<Assistant> = {}): Assistant => ({
  mode, by: 'phrase', phrase: 'hey_jarvis', heard: '', said: '', language: 'en', conversation: null, asking: null, problem: '', microphone: mode !== 'off', staying: false, knows_you: false, lesson: null, ...more,
})
const lesson = (more: Partial<Lesson> = {}): Lesson => ({ state: 'listening', sentence: 'Wake up Jarvis, open my downloads folder.', step: 2, of: 3, problem: '', ...more })
const now = (state: Assistant): void => act(() => useStore.setState({ assistant: state }))
const offer = (): HTMLElement | null => screen.queryByRole('group', { name: 'Learn my voice' })

beforeAll(() => { MotionGlobalConfig.skipAnimations = true })
afterAll(() => { MotionGlobalConfig.skipAnimations = false })
beforeEach(() => {
  localStorage.clear()
  useStore.setState({
    assistant: assistant('sleeping', { by: '' }),
    voice: { available: true, ears: true, voice: true, native: true, people: [] },
    settings: { voice: { microphone: true, wake_word: true, phrases: ['hey_jarvis'], claps: true } } as unknown as Settings,
  })
})

it('offers to learn the voice once, after the first call, and never again after a no', async () => {
  const first = render(<VoiceLine />)
  expect(offer()).toBeNull()
  now(assistant('listening'))
  expect(offer()).toBeNull()
  now(assistant('sleeping'))
  expect(offer()).not.toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Not now' }))
  await waitFor(() => expect(offer()).toBeNull())
  first.unmount()
  render(<VoiceLine />)
  now(assistant('listening'))
  now(assistant('sleeping'))
  expect(offer()).toBeNull()
})

it('offers nothing to somebody whose voice it knows, and nothing in the small window', () => {
  render(<VoiceLine brief />)
  now(assistant('listening'))
  now(assistant('sleeping'))
  expect(offer()).toBeNull()
})

it('begins the lesson with one click, shows what is to be read, and says why it has to be read again', () => {
  const asked = vi.spyOn(api, 'post').mockResolvedValue({})
  render(<VoiceLine />)
  now(assistant('listening'))
  now(assistant('sleeping'))
  fireEvent.click(screen.getByRole('button', { name: 'Learn my voice' }))
  expect(asked).toHaveBeenCalledWith('/voice/learn')
  now(assistant('sleeping', { lesson: lesson({ problem: 'That was very short. Read the whole sentence, please.' }) }))
  expect(screen.getByRole('status').textContent).toContain('“Wake up Jarvis, open my downloads folder.”')
  expect(screen.getByRole('status').textContent).toContain('2 of 3')
  expect(screen.getByText(/very short/)).toBeTruthy()
})

it('is stopped and forgotten with one click in Settings', () => {
  const removed = vi.spyOn(api, 'remove').mockResolvedValue({})
  render(<MyVoice />)
  now(assistant('sleeping', { lesson: lesson({ state: 'getting', sentence: '' }) }))
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
  now(assistant('sleeping', { knows_you: true }))
  expect(screen.getByText(/never a permission/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Forget my voice' }))
  expect(removed.mock.calls).toEqual([['/voice/learn'], ['/voice/learn']])
})

it('asks for nothing while the microphone is off', () => {
  useStore.setState({ settings: { voice: { microphone: false } } as unknown as Settings })
  render(<MyVoice />)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Learn my voice' }).disabled).toBe(true)
})
