import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { Pace } from '@/components/Pace'
import type { Diagnosis, Timing } from '@/lib/types'

const timing: Timing = {
  turns: 9, total_ms: 2800, service: 'Claude Haiku 4.5', journey_ms: 42, lost: 0, busy: 20, why: 'service', text: 'Most of the time is Claude.',
  stages: [{ id: 'ending', ms: 500 }, { id: 'reading', ms: 300 }, { id: 'thinking', ms: 1600 }, { id: 'voice', ms: 400 }],
}
const usage: Diagnosis['usage'] = {
  cpu: 34, memory: 61, memory_used: 9.8 * 2 ** 30, memory_total: 16 * 2 ** 30, nexus_cpu: 4, nexus_memory: 900 * 2 ** 20,
  busiest: [{ name: 'chrome', cpu: 22, own: false }, { name: 'NEXUS', cpu: 4, own: true }, { name: 'Code', cpu: 3, own: false }],
}
afterEach(cleanup)

describe('why an answer takes as long as it does', () => {
  it('names who one waits for, the parts of the wait, and who has the processor', () => {
    render(<Pace timing={timing} usage={usage} />)
    expect(screen.getByText('Most of the time is Claude.')).toBeTruthy()
    expect(screen.getByText('Claude Haiku 4.5', { exact: false, selector: 'figcaption span' }).textContent).toContain('1.6 s')
    expect(screen.getByText('To Claude Haiku 4.5 and back').nextSibling?.textContent).toBe('42 ms, none lost in the last hour')
    // NEXUS is named once, with its own number, and not among the others.
    expect(screen.getByText('Processor now').nextSibling?.textContent).toBe('34%, of which NEXUS 4%, chrome 22%, Code 3%')
  })

  it('says so when nothing was measured yet, and shows no line that is not there', () => {
    render(<Pace timing={{ ...timing, turns: 0, stages: [], total_ms: 0, service: '', journey_ms: null, why: 'unknown', text: 'I do not know yet.' }} usage={usage} />)
    expect(screen.getByText('I do not know yet.')).toBeTruthy()
    expect(screen.queryByRole('figure')).toBeNull()
    expect(screen.queryByText(/and back/)).toBeNull()
  })

  it('marks what can be helped', () => {
    render(<Pace timing={{ ...timing, why: 'line', journey_ms: 610, lost: 4, text: 'It is your connection.' }} usage={{ ...usage, cpu: 97 }} />)
    expect(screen.getByText('It is your connection.').className).toContain('text-amber')
    expect(screen.getByText('Processor now').nextElementSibling?.className).toBe('text-amber')
  })
})
