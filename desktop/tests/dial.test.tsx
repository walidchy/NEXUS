import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Dial, named, turnOf } from '@/components/Dial'
import type { Mark, Vitals } from '@/lib/types'
import { useStore } from '@/state/store'

const MOMENT = new Date(2026, 11, 30, 21, 2)
const mark = (title: string, hours: number, minutes = 0, day = 30): Mark => ({ at: new Date(2026, 11, day, hours, minutes).toISOString(), title, kind: 'reminder' })
const vitals = (more: Partial<Vitals> = {}): Vitals => ({ cpu: 28, own: 4, memory: 41, memory_total: 16e9, memory_used: 7e9, battery: null, ...more }) as unknown as Vitals

/** Nothing is laid out here, so the stage is told how large it is. */
const large = (width: number, height: number): void => {
  vi.spyOn(globalThis, 'ResizeObserver').mockImplementation(class {
    readonly told: ResizeObserverCallback
    constructor(told: ResizeObserverCallback) { this.told = told }
    observe(): void { this.told([], this) }
    unobserve(): void { /* */ }
    disconnect(): void { /* */ }
  })
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(width)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(height)
}

describe('where an hour stands', () => {
  it('has noon on top, midnight below, and goes round with the clock', () => {
    expect([12, 18, 0, 6].map(turnOf)).toEqual([0, 90, -180, -90])
  })
})

describe('the names beside it', () => {
  const heights = (marks: Mark[], right: boolean): number[] => named(marks, 300, 222).filter((one) => one.right === right).map((one) => one.y).sort((one, other) => one - other)

  it('stand on the side of their hour: the afternoon to the right, the morning to the left', () => {
    expect(named([mark('Call Sara', 15), mark('Send the letter', 9, 0, 31)], 300, 222).map((one) => [one.mark.title, one.right])).toEqual([['Call Sara', true], ['Send the letter', false]])
  })

  it('never cover one another, however close their hours are', () => {
    const found = heights([mark('One', 17, 50), mark('Two', 18), mark('Three', 18, 5)], true)
    expect(Math.min(found[1]! - found[0]!, found[2]! - found[1]!)).toBeGreaterThanOrEqual(46)
  })

  it('stay over the words, and push the others up when the last one has no room', () => {
    const found = heights([mark('One', 21), mark('Two', 22), mark('Three', 23)], true)
    expect(found).toEqual([222 - 92, 222 - 46, 222])
  })

  it('are the next six. The others are marks on the band', () => {
    expect(named(Array.from({ length: 9 }, (_, index) => mark(`${index}`, 10 + index)), 300, 222)).toHaveLength(6)
  })
})

describe('the dial', () => {
  beforeEach(() => useStore.setState({ vitals: [vitals()] }))

  it('says the moment, what stands in the next day, and how much is at work', async () => {
    large(1256, 688)
    render(<Dial marks={[mark('call Sara', 22, 30), mark('send the letter', 9, 0, 31)]} moment={MOMENT} />)
    expect(screen.getByText('21:02')).toBeTruthy()
    const next = screen.getByRole('list', { name: 'The next twenty-four hours' })
    expect(next.textContent).toBe('22:30Call Sara09:00Send the letter')
    expect(screen.getByText('28%')).toBeTruthy()
    // What NEXUS itself takes stands apart: a full processor is not always its doing.
    expect(screen.getByText('4%')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Open the machine screen' }))
    expect(location.hash).toBe('#/machine')
  })

  it('does not write a number under the time', () => {
    large(1256, 688)
    render(<Dial marks={[]} moment={MOMENT} />)
    expect(screen.queryByText('21')).toBeNull()
    expect(screen.getByText('18')).toBeTruthy()
  })

  it('keeps the marks and leaves out the names where there is no room for them', () => {
    large(760, 468)
    const { container } = render(<Dial marks={[mark('call Sara', 22, 30)]} moment={MOMENT} />)
    expect(screen.getByText('21:02')).toBeTruthy()
    expect(screen.queryByText('Call Sara')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Open the machine screen' })).toBeNull()
    expect(container.querySelectorAll('.fill-brass')).toHaveLength(1)
  })

  it('says nothing about a battery that is not there, or a share that is not measured yet', () => {
    large(1256, 688)
    useStore.setState({ vitals: [vitals({ own: null })] })
    const { rerender } = render(<Dial marks={[]} moment={MOMENT} />)
    expect(screen.queryByText(/battery/)).toBeNull()
    expect(screen.queryByText('NEXUS')).toBeNull()
    act(() => useStore.setState({ vitals: [vitals({ battery: 61 })] }))
    rerender(<Dial marks={[]} moment={MOMENT} />)
    expect(screen.getByText(/battery/).textContent).toContain('61%')
  })
})
