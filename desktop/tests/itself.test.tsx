import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Itself, verdict } from '@/components/Itself'
import { api } from '@/lib/api'
import type { Part, Vitals } from '@/lib/types'
import { useStore } from '@/state/store'

describe('who keeps the computer busy', () => {
  it('is not asked while there is nothing to ask about', () => {
    expect(verdict(7, 0.4)).toBe('NEXUS takes 0.4% of the processor. The whole computer is at 7%.')
    expect(verdict(30, 12, { name: 'chrome', cpu: 14, own: false })).toBe('NEXUS takes 12% of the processor. The whole computer is at 30%.')
  })
  it('is not said before it is known', () => {
    expect(verdict(76, 4.6, { name: 'chrome', cpu: 0, own: false })).toBe('NEXUS takes 4.6% of the processor. The whole computer is at 76%.')
  })
  it('may be NEXUS itself', () => {
    expect(verdict(92, 75, { name: 'NEXUS', cpu: 74, own: true })).toBe('NEXUS takes 75% of the processor, more than any other program. The whole computer is at 92%.')
  })
  it('may be something else', () => {
    expect(verdict(95, 0.6, { name: 'MsMpEng', cpu: 61, own: false })).toBe('NEXUS takes 0.6% of the processor. The whole computer is at 95%, and MsMpEng takes the most: 61%.')
  })
})

describe('what NEXUS takes', () => {
  const parts: Part[] = [
    { part: 'service', cpu: 0.4, memory_bytes: 130e6, count: 1 },
    { part: 'model', cpu: 47.2, memory_bytes: 4e9, count: 1 },
    { part: 'window', cpu: 1.3, memory_bytes: 310e6, count: 7 },
  ]
  let asked: string[] = []
  const see = (state: 'visible' | 'hidden'): void => {
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
    document.dispatchEvent(new Event('visibilitychange'))
  }
  const pass = (ms: number): Promise<void> => act(async () => { await vi.advanceTimersByTimeAsync(ms) })

  beforeEach(() => {
    vi.useFakeTimers()
    asked = []
    vi.spyOn(api, 'get').mockImplementation((path: string) => {
      asked.push(path)
      return Promise.resolve(path === '/machine/nexus' ? parts : [{ name: 'NEXUS', cpu: 48.9, own: true }])
    })
    const now: Partial<Vitals> = { cpu: 71 }
    useStore.setState({ vitals: [now as Vitals] })
  })
  afterEach(() => vi.useRealTimers())

  it('is the sum of its service, its models and its window', async () => {
    render(<Itself />)
    await pass(0)
    expect(screen.getByRole('status').textContent).toBe('NEXUS takes 49% of the processor, more than any other program. The whole computer is at 71%.')
    expect(screen.getAllByRole('listitem').map((row) => row.textContent)).toEqual([
      'ServiceUnderstands, acts and listens0.4%130 MB',
      'ModelsThink and read speech on this computer47%4.0 GB',
      'WindowWith the web view that draws it1.3%310 MB',
    ])
    expect(screen.getByText('4.4 GB of memory')).toBeTruthy()
  })

  it('is not measured for a window that nobody sees, and at once when somebody does', async () => {
    render(<Itself />)
    await pass(3000)
    await pass(3000)
    const before = asked.length
    expect(asked.filter((path) => path === '/machine/nexus').length).toBe(3)
    act(() => see('hidden'))
    await pass(60_000)
    expect(asked.length).toBe(before)
    act(() => see('visible'))
    await pass(0)
    expect(asked.length).toBeGreaterThan(before)
  })
})
