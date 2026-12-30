import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { App } from '@/App'
import { api } from '@/lib/api'
import type { Download, Settings as Chosen, VoiceStatus } from '@/lib/types'
import * as voice from '@/lib/voice'
import Settings from '@/screens/Settings'
import { useStore } from '@/state/store'

const part = (id: string, more: Partial<Download> = {}): Download => ({ id, kind: 'voice', name: id, detail: '', licence: 'Apache-2.0', state: 'ready', done: 0, total: 0, bytes: 92_886_853, missing: 0, error: null, ...more })
const speech = part('voice', { name: 'Speech' })
const george = part('voice-george', { name: 'George', state: 'absent', missing: 92_886_853 })
const status: VoiceStatus = {
  available: true, ears: true, voice: true, native: true,
  people: [{ id: 'atlas', name: 'Atlas', kind: 'man', pitch: 89, pack: 'voice', accent: '' }, { id: 'george', name: 'George', kind: 'man', pitch: 143, pack: 'voice-george', accent: 'British' }],
}
const settings = {
  interface: { reply_in: 'auto', name: '' }, model: { provider: 'none', url: '', name: '', embedder: '', stand_in: false }, alerts: { enabled: false }, retention: { conversations_days: 90 },
  voice: { microphone: true, speak: true, wake_word: true, phrases: ['hey_jarvis'], claps: true, greeting: true, chime: true, device: '', speed: 1, volume: 0.9, speaker: 'george', hears: 'european', shows: 'small' },
  project_roots: [], file_roots: [], trust: 'full', trust_chosen: true, shortcut: 'Ctrl+Alt+Space', stop_shortcut: 'Ctrl+Alt+Escape',
} as unknown as Chosen

const show = (page: string, speaker: string, packs: Download[]): void => {
  vi.spyOn(api, 'get').mockImplementation((path) => Promise.resolve(path === '/downloads' ? packs : path === '/day' ? { mail: { address: '', ready: false }, calendars: [], place: '' } : []))
  useStore.setState({ detail: page, voice: status, downloads: {}, settings: { ...settings, voice: { ...settings.voice, speaker } } })
  render(<Settings />)
}

beforeEach(() => {
  vi.spyOn(api, 'patch').mockImplementation((_path, sent) => Promise.resolve({ ...settings, voice: { ...settings.voice, ...(sent as Partial<Chosen>).voice } }))
})

it('offers the part of the chosen voice on the first page, and no other one', async () => {
  show('', 'george', [part('ears', { kind: 'ears' }), part('ears-darija', { kind: 'ears', state: 'absent', missing: 9 }), speech, george])
  await screen.findByText('George')
  expect(screen.getAllByRole('button', { name: 'Get it' })).toHaveLength(1)
})

it('says nothing of a part that the chosen voice does not need', async () => {
  show('', 'atlas', [part('ears', { kind: 'ears' }), speech, george])
  await waitFor(() => expect(api.get).toHaveBeenCalledWith('/downloads'))
  expect(screen.queryByText('George')).toBeNull()
})

it('fetches what a voice needs with the click that chooses him, and does not let another one say his name', async () => {
  const asked = vi.spyOn(api, 'post').mockResolvedValue({})
  const said = vi.spyOn(voice, 'speak').mockResolvedValue()
  show('advanced', 'atlas', [speech, george])
  const card = await screen.findByRole('radio', { name: /^George ?British man, 92\.9 MB to get$/ })
  fireEvent.click(card)
  await waitFor(() => expect(asked).toHaveBeenCalledWith('/downloads/voice-george'))
  expect(api.patch).toHaveBeenCalledWith('/settings', { voice: { speaker: 'george' } })
  expect(said).not.toHaveBeenCalled()
})

it('lets a voice that is here say who he is', async () => {
  const asked = vi.spyOn(api, 'post').mockResolvedValue({})
  const said = vi.spyOn(voice, 'speak').mockResolvedValue()
  show('advanced', 'atlas', [speech, { ...george, state: 'ready', missing: 0 }])
  fireEvent.click(await screen.findByRole('radio', { name: /^George ?British man, 143 Hz$/ }))
  await waitFor(() => expect(said).toHaveBeenCalledWith('I am George. This is how I sound.', 'en'))
  expect(asked).not.toHaveBeenCalled()
})

it('asks which window comes when it is called, where there are windows', async () => {
  show('', 'atlas', [part('ears', { kind: 'ears' }), speech])
  fireEvent.click(await screen.findByRole('radio', { name: 'Whole window' }))
  await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/settings', { voice: { shows: 'full' } }))
  await screen.findByText(/The whole window comes in front/)
  act(() => useStore.setState({ voice: { ...status, native: false } }))
  expect(screen.queryByRole('radio', { name: 'Whole window' })).toBeNull()
})

it('comes with the page that shows what is heard, whatever was open in it', async () => {
  vi.spyOn(api, 'get').mockResolvedValue([])
  render(<App />)
  act(() => useStore.setState({ screen: 'settings', detail: 'updates' }))
  act(() => { dispatchEvent(new Event('nexus:front')) })
  await waitFor(() => expect(useStore.getState().screen).toBe('center'))
})

it('says in a trial why two claps were not taken for a call', async () => {
  vi.spyOn(api, 'remove').mockResolvedValue({})
  show('advanced', 'atlas', [speech])
  act(() => useStore.setState({ trial: { phrases: {}, claps: 0, missed: 'after', seconds: 4, loudest: -12, quietest: -60 } }))
  await screen.findByText(/something as loud came right after them/)
  act(() => useStore.setState({ trial: { phrases: {}, claps: 1, missed: '', seconds: 5, loudest: -12, quietest: -60 } }))
  expect(screen.queryByText(/something as loud came right after them/)).toBeNull()
})
