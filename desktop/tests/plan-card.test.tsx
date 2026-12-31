import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { PlanCard } from '@/components/PlanCard'
import type { Settings } from '@/lib/types'
import { useStore } from '@/state/store'
import { plan, step } from './samples'

const sent = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>()
beforeEach(() => {
  sessionStorage.setItem('nexus', JSON.stringify({ base: 'http://127.0.0.1:1', token: 'key' }))
  sent.mockReset().mockImplementation(() => Promise.resolve(new Response(null, { status: 204 })))
  vi.stubGlobal('fetch', sent)
})
const calls = () => sent.mock.calls.map(([url, init]) => ({ url: url.replace(/^.*\/api/, ''), body: JSON.parse(init?.body as string) as unknown }))
const show = (steps: ReturnType<typeof step>[], more = {}) => render(<PlanCard plan={plan(steps, more)} picked={null} onPick={() => undefined} />)

describe('a finished step', () => {
  it('is called verified only when it was looked at again', () => {
    show([
      step('a', { state: 'done', title: 'Start the backend', evidence: [{ ok: true, label: 'Port 8000 answers', detail: '', took_ms: 12 }] }),
      step('b', { state: 'done', title: 'Open the folder' }),
      step('c', { state: 'already', title: 'Start PostgreSQL' }),
    ])
    const word = (title: string): string => within(screen.getByText(title).closest('button')!).getByText(/^(Verified|Done|Already so)$/).textContent
    expect(word('Start the backend')).toBe('Verified')
    expect(word('Open the folder')).toBe('Done')
    expect(word('Start PostgreSQL')).toBe('Already so')
    // The count above them is of what is finished, checked or not.
    expect(screen.getByText('3 of 3 finished')).toBeDefined()
  })
})

describe('permission', () => {
  it('is given for exactly the step that was shown', async () => {
    show([step('a', { state: 'waiting' })])
    await userEvent.click(screen.getByRole('button', { name: 'For an hour' }))
    expect(calls()).toEqual([{ url: '/plans/plan_1/steps/a/answer', body: { choice: 'hour', fingerprint: 'print-a' } }])
  })

  it('cannot be remembered for something that cannot be undone', () => {
    show([step('a', { state: 'waiting', risk: 'destructive', rememberable: false, reason: 'Cannot be undone' })])
    expect(screen.getAllByText(/Cannot be undone/), 'said once').toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Allow once' })).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Always' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'For an hour' })).toBeNull()
  })

  it('shows an e-mail whole before it is sent', async () => {
    const text = 'Hello Ahmed,\n\nThursday at 10 is fine.\n\nWalid'
    show([step('a', { state: 'waiting', tool: 'mail.send', risk: 'destructive', rememberable: false, params: { to: 'ahmed@example.com', subject: 'Re: Thursday', text, answers: 1 } })])
    expect(screen.getByText('ahmed@example.com')).toBeDefined()
    expect(screen.getByText('Re: Thursday')).toBeDefined()
    expect(screen.getByText(/Thursday at 10 is fine/).textContent).toBe(text)
    await userEvent.click(screen.getByRole('button', { name: 'Send it' }))
    expect(calls()).toEqual([{ url: '/plans/plan_1/steps/a/answer', body: { choice: 'once', fingerprint: 'print-a' } }])
  })

  it('can be given once for all files of a project, until the task ends', async () => {
    const shop = 'C:\\Users\\me\\code\\shop'
    show([step('a', { state: 'waiting', risk: 'sensitive', rememberable: false, spreads: 'files', within: shop, reason: 'Proposed by the language model' })])
    expect(screen.getByText('~\\code\\shop').closest('p')!.textContent).toBe('Proposed by the language model. One yes can be for all files in ~\\code\\shop until this task ends.')
    await userEvent.click(screen.getByRole('button', { name: 'Allow in this task' }))
    expect(calls()).toEqual([{ url: '/plans/plan_1/steps/a/answer', body: { choice: 'task', fingerprint: 'print-a' } }])
    expect(screen.getByRole('button', { name: 'Only this step' })).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Allow once' })).toBeNull()
  })

  it('for a whole plan leaves out what cannot be undone and what was already allowed', async () => {
    show([
      step('a', { state: 'waiting' }), step('b', { needs: ['a'] }), step('c', { allowed: true }),
      step('d', { risk: 'destructive' }), step('e', { decision: 'allow' }),
    ])
    expect(screen.getByText('2 steps need you')).toBeDefined()
    await userEvent.click(screen.getByRole('button', { name: 'Allow all once' }))
    await waitFor(() => expect(calls()).toHaveLength(2))
    expect(calls().map(({ url }) => url)).toEqual(['/plans/plan_1/steps/b/answer', '/plans/plan_1/steps/a/answer'])
  })
})

describe('the choice of what NEXUS does without asking, for somebody who never made it', () => {
  const settings = (more: Partial<Settings> = {}): void => {
    useStore.setState({ settings: { trust: 'ask', trust_chosen: false, ...more } as Settings })
    // The service answers a change with the settings as they are afterwards.
    sent.mockImplementation((_, init) => Promise.resolve(init?.method === 'PATCH' ? Response.json({ ...useStore.getState().settings, ...(JSON.parse(init.body as string) as object) }) : new Response(null, { status: 204 })))
  }
  const offer = () => screen.queryByRole('group', { name: 'Choose once what NEXUS does without asking' })

  it('is offered where NEXUS asks, and the step goes ahead when the answer covers it', async () => {
    settings()
    show([step('a', { state: 'waiting', risk: 'low' })])
    await userEvent.click(within(offer()!).getByRole('button', { name: 'Full access' }))
    await waitFor(() => expect(calls()).toHaveLength(2))
    expect(calls()).toEqual([
      { url: '/settings', body: { trust: 'full', trust_chosen: true, desktop_control: true, vision: true } },
      { url: '/plans/plan_1/steps/a/answer', body: { choice: 'once', fingerprint: 'print-a' } },
    ])
    expect(offer()).toBeNull()
  })

  it('does not allow what cannot be undone: that is asked once in every level', async () => {
    settings()
    show([step('a', { state: 'waiting', risk: 'destructive', rememberable: false })])
    await userEvent.click(within(offer()!).getByRole('button', { name: 'Full access' }))
    await waitFor(() => expect(offer()).toBeNull())
    expect(calls()).toEqual([{ url: '/settings', body: { trust: 'full', trust_chosen: true, desktop_control: true, vision: true } }])
  })

  it('is answered with “keep asking” once, and not offered again', async () => {
    settings()
    show([step('a', { state: 'waiting' })])
    await userEvent.click(within(offer()!).getByRole('button', { name: 'Keep asking me' }))
    await waitFor(() => expect(offer()).toBeNull())
    expect(calls()).toEqual([{ url: '/settings', body: { trust: 'ask', trust_chosen: true } }])
    expect(screen.getByRole('button', { name: 'Allow once' })).toBeDefined()
  })

  it.each([{ trust_chosen: true }, { trust: 'read' as const }, { trust: 'full' as const }])('is not offered to somebody who chose: %o', (chosen) => {
    settings(chosen)
    show([step('a', { state: 'waiting' })])
    expect(offer()).toBeNull()
  })
})

describe('a finished plan', () => {
  it('shows the reason of a failure and how to go on', () => {
    show([step('a', { state: 'failed', error: 'Nothing answers on port 5432.', hint: 'Start PostgreSQL first.' })], { state: 'failed', finished_at: '2026-12-24T20:00:04Z' })
    expect(screen.getByText(/Nothing answers on port 5432/)).toBeDefined()
    expect(screen.getByText('Start PostgreSQL first.')).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Cancel this plan' })).toBeNull()
  })

  it('opens the evidence of a step', async () => {
    const pick = vi.fn()
    const done = step('a', { state: 'done', evidence: [{ ok: true, label: 'Port 5432 answers', detail: 'PostgreSQL 16', took_ms: 12 }] })
    const { rerender } = render(<PlanCard plan={plan([done])} picked={null} onPick={pick} />)
    await userEvent.click(within(screen.getByRole('listitem')).getByRole('button', { name: /Step a/ }))
    expect(pick).toHaveBeenCalledWith('a')
    rerender(<PlanCard plan={plan([done])} picked="a" onPick={pick} />)
    expect(screen.getByText('Port 5432 answers')).toBeDefined()
    expect(screen.getByText('12 ms')).toBeDefined()
  })
})
