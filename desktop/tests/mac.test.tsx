import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Allowed } from '@/components/Allowed'
import { TitleBar } from '@/components/Frame'
import { system } from '@/lib/system'
import type { Allowance, MachineFacts } from '@/lib/types'
import { Welcome } from '@/screens/Welcome'
import { useStore } from '@/state/store'

vi.mock('@/core/Core', () => ({ Core: () => null }))

const asked: string[] = []
let given: Allowance['id'][] = []
let others: Partial<Allowance> = {}
const ALL: Allowance['id'][] = ['microphone', 'accessibility', 'screen']
const CALLED: Record<Allowance['id'], string> = { microphone: 'Microphone', accessibility: 'Accessibility', screen: 'Screen Recording' }

beforeEach(() => {
  asked.length = 0
  sessionStorage.setItem('nexus', JSON.stringify({ base: 'http://127.0.0.1:5000', token: 't' }))
  given = []
  others = {}
  vi.stubGlobal('fetch', vi.fn((url: string, options?: RequestInit) => {
    const path = new URL(url, location.href).pathname
    if (options?.method && options.method !== 'GET') asked.push(`${options.method} ${path}`)
    const body = path.includes('/permissions') ? ALL.map((id) => ({ id, given: given.includes(id), called: CALLED[id], some: false, by_hand: false, ...(id === 'accessibility' ? others : {}) })) : path.endsWith('/downloads') ? [] : {}
    return Promise.resolve(new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } }))
  }))
  useStore.setState({ link: 'live', firstRun: false, bar: true, machine: { system: 'macOS 15.8', host: 'Sara’s MacBook Air' } as MachineFacts })
})
afterEach(() => vi.useRealTimers())

describe('the words of a system', () => {
  it('are those that its user reads everywhere else', () => {
    expect([system('macOS 15.8').key('B'), system('Windows 11').key('B'), system('Linux 6.8').key('B')]).toEqual(['⌘B', 'Ctrl B', 'Ctrl B'])
    expect(system('macOS 15.8').start.label).toBe('Open at login')
    expect(system('Windows 11').start.label).toBe('Start with Windows')
    // The page itself knows it before the service has answered.
    expect(system('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15').mac).toBe(true)
    expect(system('Mozilla/5.0 (Windows NT 10.0; Win64; x64)').mac).toBe(false)
  })

  it('reach the top of the window', () => {
    render(<TitleBar />)
    expect(screen.getByRole('button', { name: 'Close the side bar (⌘B)' })).toBeTruthy()
    expect(screen.getByText('Sara’s MacBook Air')).toBeTruthy()
  })
})

describe('what macOS asks', () => {
  it('is asked for one by one, and looked up until every answer is a yes', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    render(<Allowed />)
    expect(await screen.findAllByRole('button', { name: 'Allow' })).toHaveLength(3)
    await user.click(screen.getAllByRole('button', { name: 'Allow' })[1]!)
    expect(asked).toEqual(['POST /api/machine/permissions/accessibility'])
    // The answer is given to macOS, in a window of its own.
    given = ['accessibility']
    await act(() => vi.advanceTimersByTimeAsync(2100))
    expect(screen.getAllByRole('button', { name: 'Allow' })).toHaveLength(2)
    given = [...ALL]
    await act(() => vi.advanceTimersByTimeAsync(2100))
    expect(screen.getAllByText('Allowed')).toHaveLength(3)
    // Then nobody asks any more.
    const calls = vi.mocked(fetch).mock.calls.length
    await act(() => vi.advanceTimersByTimeAsync(10_000))
    expect(vi.mocked(fetch).mock.calls).toHaveLength(calls)
  })
})

describe('from macOS 27.3 on', () => {
  const steps = () => screen.queryByRole('list', { name: 'How to allow it: System & App Protection Override' })

  it('says what is to be done by hand, until it is done', async () => {
    others = { called: 'System & App Protection Override', by_hand: true }
    vi.useFakeTimers({ shouldAdvanceTime: true })
    render(<Allowed />)
    expect(await screen.findByText(/macOS calls this System & App Protection Override\.$/)).toBeTruthy()
    expect(steps()?.children).toHaveLength(4)
    given = ['accessibility']
    await act(() => vi.advanceTimersByTimeAsync(2100))
    expect(steps()).toBeNull()
  })

  it('leaves a choice of a few programs as it is, and lets it be changed', async () => {
    others = { called: 'System & App Protection Override', by_hand: true, some: true }
    render(<Allowed />)
    expect(await screen.findByRole('button', { name: 'Change' })).toBeTruthy()
    expect(screen.getByText(/You allowed it a few programs\.$/)).toBeTruthy()
    expect(steps()).toBeNull()
  })
})

describe('the first minute', () => {
  const steps = (): string => screen.getByRole('list').getAttribute('aria-label') ?? ''

  it('has a step more on a Mac, for its questions', async () => {
    const user = userEvent.setup()
    render(<Welcome />)
    expect(steps()).toBe('Step 1 of 4')
    await user.type(screen.getByLabelText('Your name'), 'Sara')
    await user.click(screen.getByRole('button', { name: 'Begin' }))
    await screen.findByText('How much may it do without asking?')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    await screen.findByText('What macOS asks you')
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    await waitFor(() => expect(steps()).toBe('Step 4 of 4'))
  })

  it('and none on Windows', () => {
    useStore.setState({ machine: { system: 'Windows 11', host: 'SARA' } as MachineFacts })
    render(<Welcome />)
    expect(steps()).toBe('Step 1 of 3')
  })

  it('says of a choice what it means once it is the chosen one', async () => {
    const user = userEvent.setup()
    render(<Welcome />)
    await user.click(screen.getByRole('button', { name: 'Begin' }))
    const look = await screen.findByRole('radio', { name: 'Look only' })
    expect(screen.getByRole('radio', { name: /^Full access.*Passwords and card numbers stay yours/ })).toBeTruthy()
    await user.click(look)
    expect(screen.getByRole('radio', { name: /^Look only.*changes nothing/ })).toBeTruthy()
    expect(screen.getByRole('radio', { name: 'Full access' })).toBeTruthy()
  })
})
