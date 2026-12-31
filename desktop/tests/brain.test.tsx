import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BetterMind } from '@/components/Brain'
import { WhoThinks } from '@/components/WhoThinks'
import { api } from '@/lib/api'
import type { Download, Mind, Settings } from '@/lib/types'
import { useStore } from '@/state/store'

const mind: Mind = {
  provider: 'local', label: 'Built-in · Balanced', private: true, ready: true, awake: false, keys: [], key_saved: false, resting: null, spare: null,
  suited: { pack: 'mind-quick', context: 8192, why: '' }, better: { pack: 'mind-quick', bytes: 2_620_370_976 },
}

beforeEach(() => useStore.setState({ mind, downloads: {} }))

it('offers the better model once, gets it with one press, and shows how far it is', async () => {
  const asked = vi.spyOn(api, 'post').mockResolvedValue({})
  render(<BetterMind />)
  expect(screen.getByText(/answers faster and understands more/).textContent).toContain('2.6 GB')
  fireEvent.click(screen.getByRole('button', { name: 'Get it' }))
  expect(asked).toHaveBeenCalledWith('/downloads/mind-quick')
  act(() => useStore.setState({ downloads: { 'mind-quick': { state: 'downloading', done: 1_310_000_000, total: 2_620_370_976 } } }))
  expect(screen.getByText('1.3 GB of 2.6 GB')).toBeTruthy()
  // It has arrived, and NEXUS thinks with it.
  act(() => useStore.setState({ mind: { ...mind, better: null } }))
  await waitFor(() => expect(screen.queryByRole('group', { name: 'A better model' })).toBeNull())
})

it('says why it did not arrive, and tries again', () => {
  const asked = vi.spyOn(api, 'post').mockResolvedValue({})
  useStore.setState({ downloads: { 'mind-quick': { state: 'failed', error: 'The download stopped. Check the connection and try again.' } } })
  render(<BetterMind />)
  expect(screen.getByText(/The download stopped/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(asked).toHaveBeenCalledWith('/downloads/mind-quick')
})

it('is quiet for whoever has the right one, and after “later”', async () => {
  useStore.setState({ mind: { ...mind, better: null } })
  const { unmount } = render(<BetterMind />)
  expect(screen.queryByRole('group')).toBeNull()
  unmount()
  useStore.setState({ mind })
  render(<BetterMind />)
  fireEvent.click(screen.getByRole('button', { name: 'Later' }))
  await waitFor(() => expect(screen.queryByRole('group')).toBeNull())
})

describe('who thinks', () => {
  const quick = { id: 'mind-quick', kind: 'mind', name: 'Quick', detail: 'Small and fast.', licence: 'Apache-2.0', state: 'absent', done: 0, total: 0, bytes: 3e9, missing: 3e9, error: '' } as Download
  const settings = (model: Partial<Settings['model']>): Settings => ({ model: { provider: 'none', url: '', name: '', embedder: '', stand_in: false, ...model } }) as Settings
  const nobody: Mind = { ...mind, provider: 'none', label: 'No language model', ready: false, awake: null, better: null }
  const claude: Mind = { ...nobody, provider: 'claude', label: 'Claude Haiku 5.5', private: false, ready: true, keys: ['claude'], key_saved: true }
  const show = (model: Partial<Settings['model']>, now: Mind, packs = [quick], models: string[] = []) => {
    vi.spyOn(api, 'get').mockImplementation((path) => Promise.resolve(path === '/downloads' ? packs : path === '/mind/models' ? models : []))
    useStore.setState({ settings: settings(model), mind: now, downloads: {} })
    render(<WhoThinks />)
  }
  afterEach(() => { cleanup(); vi.restoreAllMocks() })

  it('takes one key and one press to think with Claude, and says what came back', async () => {
    show({}, nobody)
    const saved = vi.spyOn(api, 'put').mockResolvedValue({ works: true, why: '', problem: '', label: 'Claude Haiku 5.5' })
    const changed = vi.spyOn(api, 'patch')
    fireEvent.click(screen.getByRole('radio', { name: 'Claude' }))
    // Looking at it changes nothing: until the key is sent nobody thinks, and what it means is said before.
    expect(changed).not.toHaveBeenCalled()
    expect(screen.getByText(/is sent to Claude\. Passwords and keys are removed first/)).toBeTruthy()
    expect(screen.queryByLabelText('Address')).toBeNull()
    const button = screen.getByRole('button', { name: 'Save and try it' })
    expect(button).toHaveProperty('disabled', true)
    fireEvent.change(screen.getByLabelText(/^Key/), { target: { value: 'sk-ant-test' } })
    fireEvent.click(button)
    expect(saved).toHaveBeenCalledWith('/mind', { provider: 'claude', key: 'sk-ant-test', url: '', name: '' })
    await screen.findByText('Claude Haiku 5.5 answered. It thinks for NEXUS from now on.')
    expect(screen.getByLabelText(/^Key/)).toHaveProperty('value', '')
  })

  it.each([
    ['key', 'Claude did not accept the key: invalid x-api-key', /Check that the whole key was copied/],
    ['credit', 'Claude asks for payment: Your credit balance is too low.', /Add credit on its site/],
    ['offline', 'Claude cannot be reached.', /asked again with your next request/],
  ] as const)('says in words why it does not work: %s', async (why, problem, then) => {
    show({}, nobody)
    vi.spyOn(api, 'put').mockResolvedValue({ works: false, why, problem, label: 'Claude Haiku 5.5' })
    fireEvent.click(screen.getByRole('radio', { name: 'Claude' }))
    fireEvent.change(screen.getByLabelText(/^Key/), { target: { value: 'sk-ant-test' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save and try it' }))
    expect((await screen.findByText(then)).textContent).toContain(problem)
  })

  it('asks for an address and a model only for a service it does not know', async () => {
    show({}, nobody)
    const saved = vi.spyOn(api, 'put').mockResolvedValue({ works: true, why: '', problem: '', label: 'api.example.com · big' })
    fireEvent.click(screen.getByRole('radio', { name: 'Another service' }))
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://api.example.com/v1' } })
    expect(screen.getByRole('button', { name: 'Save and try it' })).toHaveProperty('disabled', true)
    fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'big' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save and try it' }))
    expect(saved).toHaveBeenCalledWith('/mind', { provider: 'service', key: '', url: 'https://api.example.com/v1', name: 'big' })
    await screen.findByText(/api\.example\.com · big answered/)
  })

  it('offers the models of the key, and one that was picked is tried at once', async () => {
    show({ provider: 'claude', name: 'claude-haiku-5-5' }, claude, [], ['claude-haiku-5-5', 'claude-sonnet-5-6'])
    const saved = vi.spyOn(api, 'put').mockResolvedValue({ works: true, why: '', problem: '', label: 'Claude Sonnet 5.6' })
    const list = await screen.findByLabelText('Model of Claude')
    expect(list).toHaveProperty('value', 'claude-haiku-5-5')
    fireEvent.change(list, { target: { value: 'claude-sonnet-5-6' } })
    expect(saved).toHaveBeenCalledWith('/mind', { provider: 'claude', key: '', url: '', name: 'claude-sonnet-5-6' })
    await screen.findByText(/Claude Sonnet 5\.6 answered/)
  })

  it('shows why a service rests, who answers meanwhile, and asks it again on one press', async () => {
    const problem = 'Claude asks for payment: Your credit balance is too low.'
    show({ provider: 'claude' }, { ...claude, spare: 'Built-in · Quick', resting: { why: 'credit', problem, seconds: 3480 } })
    const again = vi.spyOn(api, 'post').mockResolvedValue({ works: true })
    const told = screen.getByText(/credit balance is too low/)
    expect(told.textContent).toBe(`${problem} Built-in · Quick answers in its place. It is asked again in 58 minutes.`)
    fireEvent.click(screen.getAllByRole('button', { name: 'Try again' })[0]!)
    await waitFor(() => expect(again).toHaveBeenCalledWith('/mind/again'))
    expect(screen.getByText('Built-in · Quick answers when the service cannot, more slowly and less well.')).toBeTruthy()
  })

  it('says that macOS asks for the key after an update, and lets it ask once more', async () => {
    const problem = 'After an update macOS asks for the password of this Mac before NEXUS may use the key of Claude.'
    show({ provider: 'claude' }, { ...claude, ready: false, resting: { why: 'locked', problem, seconds: 3600 } })
    const again = vi.spyOn(api, 'post').mockResolvedValue({ works: false })
    expect(screen.getByText(problem).textContent).toBe(problem)
    fireEvent.click(screen.getByRole('button', { name: 'Ask me again' }))
    await waitFor(() => expect(again).toHaveBeenCalledWith('/mind/again'))
  })

  it('lets nobody else think until the user says so, and then offers the model for this computer', async () => {
    show({ provider: 'claude' }, claude)
    const changed = vi.spyOn(api, 'patch').mockResolvedValue(settings({ provider: 'claude', stand_in: true }))
    const stands = screen.getByRole('switch', { name: 'Let the model on this computer stand in' })
    expect(stands.getAttribute('aria-checked')).toBe('false')
    expect(screen.queryByRole('button', { name: 'Get it' })).toBeNull()
    fireEvent.click(stands)
    expect(changed).toHaveBeenCalledWith('/settings', { model: { stand_in: true } })
    expect(await screen.findByRole('button', { name: 'Get it' })).toBeTruthy()
  })

  it('chooses this computer with one press, and nobody with another', () => {
    show({ provider: 'claude' }, claude)
    const changed = vi.spyOn(api, 'patch').mockResolvedValue(settings({ provider: 'local' }))
    fireEvent.click(screen.getByRole('radio', { name: 'This computer' }))
    expect(changed).toHaveBeenCalledWith('/settings', { model: { provider: 'local', url: '', name: 'mind-quick' } })
    fireEvent.click(screen.getByRole('radio', { name: 'Nobody' }))
    expect(changed).toHaveBeenLastCalledWith('/settings', { model: { provider: 'none', url: '', name: '' } })
  })
})
