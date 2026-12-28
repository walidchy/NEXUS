import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Automations, Offered } from '@/components/Automations'
import { api } from '@/lib/api'
import type { Automation, AutomationOffer, Review } from '@/lib/types'

const step: Review['steps'][number] = { node: 'step1', title: 'Start the backend of Shop', tool: 'project.start', risk: 'sensitive', scope: 'npm run dev', fingerprint: 'f1' }
const workflow = { name: 'Start the backend of shop', summary: 'every weekday at 9, start the backend of shop', nodes: [] }
const kept: Automation = { ...workflow, id: 'auto_1', enabled: false, when: ['Every weekday at 09:00'], next_run: null, running: false }
const offer: AutomationOffer = { when: 'Every weekday at 09:00', workflow, steps: [step] }

let rows: Automation[]
beforeEach(() => {
  rows = []
  vi.spyOn(api, 'get').mockImplementation((path: string) => Promise.resolve((path.endsWith('/review') ? { steps: [step], problems: [] } : rows) as never))
})

describe('an order with a schedule', () => {
  it('shows every step, and turns on exactly these', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue(kept)
    render(<Offered offer={offer} />)
    expect(screen.getByText('Start the backend of Shop')).toBeTruthy()
    fireEvent.click(await screen.findByRole('button', { name: 'Turn it on' }))
    await waitFor(() => { expect(post).toHaveBeenCalledWith('/automations/begin', { workflow, approved: ['f1'] }) })
  })

  it('has no button once it is on, also when a spoken yes did it', async () => {
    rows = [{ ...kept, enabled: true, next_run: '2027-01-04T08:00:00+00:00' }]
    render(<Offered offer={offer} />)
    expect(await screen.findByText(/^It is on\. Next: /)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Turn it on' })).toBeNull()
  })
})

describe('the list in Settings', () => {
  it('begins empty, with nothing ready-made in it', async () => {
    render(<Automations />)
    expect(await screen.findByText('Nothing runs by itself yet.')).toBeTruthy()
    expect(screen.queryAllByRole('button')).toHaveLength(0)
  })

  it('shows what one will do before it is turned on', async () => {
    rows = [kept]
    const post = vi.spyOn(api, 'post').mockResolvedValue(kept)
    render(<Automations />)
    fireEvent.click(await screen.findByRole('switch', { name: 'Start the backend of shop' }))
    expect(await screen.findByText('Start the backend of Shop')).toBeTruthy()
    expect(post).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Turn it on' }))
    await waitFor(() => { expect(post).toHaveBeenCalledWith('/automations/auto_1/enable', { approved: ['f1'] }) })
  })

  it('turns one off, runs it now and deletes it with one press each', async () => {
    rows = [{ ...kept, enabled: true }]
    const [post, remove] = [vi.spyOn(api, 'post').mockResolvedValue({ run: 'run_1' }), vi.spyOn(api, 'remove').mockResolvedValue(undefined)]
    render(<Automations />)
    fireEvent.click(await screen.findByRole('switch', { name: 'Start the backend of shop' }))
    fireEvent.click(screen.getByRole('button', { name: 'Run “Start the backend of shop” now' }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete “Start the backend of shop”' }))
    await waitFor(() => { expect(remove).toHaveBeenCalledWith('/automations/auto_1') })
    expect(post.mock.calls.map(([path]) => path)).toEqual(['/automations/auto_1/disable', '/automations/auto_1/run'])
  })
})
