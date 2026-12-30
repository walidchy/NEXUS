import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import Conversation from '@/screens/Conversation'
import { useStore } from '@/state/store'
import { message, plan, step } from './samples'

beforeEach(() => {
  sessionStorage.setItem('nexus', JSON.stringify({ base: 'http://127.0.0.1:1', token: 'key' }))
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(null, { status: 204 }))))
})

describe('a conversation', () => {
  it('shows the plan of an order once, in the place of a line without words, and then the answer', () => {
    const done = plan([step('a', { state: 'done' })], { state: 'completed', request: 'create a folder called notes' })
    useStore.setState({
      chat: 'chat_1',
      plans: { [done.id]: done },
      messages: [
        message('m1', { role: 'user', text: 'create a folder called notes' }),
        message('m2', { text: '', data: { plan: done.id } }),
        message('m3', { text: 'Done.', data: { plan: done.id } }),
      ],
    })
    render(<Conversation />)
    const cards = screen.getAllByRole('article', { name: 'Plan: create a folder called notes' })
    expect(cards).toHaveLength(1)
    // In the order things happened: what was asked, what was done, then the answer.
    const [asked] = screen.getAllByText('create a folder called notes')
    expect(asked!.compareDocumentPosition(cards[0]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(cards[0]!.compareDocumentPosition(screen.getByText('Done.')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('does not say the request twice, and shows a look that is over in one line', () => {
    const made = plan([step('a', { state: 'done', title: 'Create the folder notes' })], { id: 'plan_made', state: 'completed', request: 'create a folder called notes' })
    const looked = plan([step('b', { state: 'done', risk: 'read_only', title: 'Look at the clock', summary: 'Wednesday, 02:01' })], { id: 'plan_looked', state: 'completed', request: 'what time is it' })
    useStore.setState({
      chat: 'chat_1',
      plans: { [made.id]: made, [looked.id]: looked },
      messages: [
        message('m1', { role: 'user', text: 'create a folder called notes' }),
        message('m2', { text: '', data: { plan: made.id } }),
        message('m3', { role: 'user', text: 'what time is it' }),
        message('m4', { text: '', data: { plan: looked.id } }),
        message('m5', { text: 'It is 02:01.', data: { plan: looked.id } }),
      ],
    })
    render(<Conversation />)
    // Once each: in the user's own line. The card under it begins with where it came from.
    expect(screen.getAllByText('create a folder called notes')).toHaveLength(1)
    expect(screen.getAllByText('what time is it')).toHaveLength(1)
    expect(screen.getByRole('article', { name: 'Plan: create a folder called notes' })).toBeDefined()
    // A look has no card, no count of steps and nothing to press.
    expect(screen.queryByRole('article', { name: 'Plan: what time is it' })).toBeNull()
    expect(screen.getByText('Look at the clock')).toBeDefined()
    expect(screen.getByText('Wednesday, 02:01')).toBeDefined()
    expect(screen.getAllByText(/of 1 finished/)).toHaveLength(1)
  })

  it('says once why somebody else answers, and offers the model for this computer when nobody could', async () => {
    const quick = { id: 'mind-quick', kind: 'mind', name: 'Quick', detail: 'Small and fast.', licence: 'Apache-2.0', state: 'absent', bytes: 3e9, missing: 3e9 }
    vi.spyOn(api, 'get').mockResolvedValue([quick])
    const notice = 'Claude has no credit left. The model on this computer answers now, and it will be a little slower.'
    useStore.setState({
      chat: 'chat_1',
      messages: [
        message('m1', { text: 'Tokyo.', data: { by: 'Built-in · Quick', notice } }),
        message('m2', { text: 'Claude has no credit left. Plain orders still work.', data: { by: 'Claude Haiku 5.5', offer: 'mind-quick' } }),
      ],
    })
    render(<Conversation />)
    const [told, answer] = [screen.getByText(notice), screen.getByText('Tokyo.')]
    expect(told.compareDocumentPosition(answer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(await screen.findByRole('button', { name: 'Get it' })).toBeTruthy()
  })

  it('shows each plan of a conversation', () => {
    const first = plan([step('a', { state: 'done' })], { id: 'plan_1', state: 'completed', request: 'prepare Shop' })
    const second = plan([step('b', { state: 'done' })], { id: 'plan_2', state: 'completed', request: 'stop Shop' })
    useStore.setState({
      chat: 'chat_1',
      plans: { plan_1: first, plan_2: second },
      messages: [message('m1', { text: '', data: { plan: 'plan_1' } }), message('m2', { text: 'Stopped.', data: { plan: 'plan_2' } })],
    })
    render(<Conversation />)
    expect(screen.getByRole('article', { name: 'Plan: prepare Shop' })).toBeDefined()
    expect(screen.getByRole('article', { name: 'Plan: stop Shop' })).toBeDefined()
  })
})
