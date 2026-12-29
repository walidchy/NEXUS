import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'
import { YourDay } from '@/components/YourDay'
import type { Day } from '@/lib/types'

const NOTHING: Day = { mail: { address: '', ready: false }, calendars: [], place: '' }
let day: Day
let refuse: string
const calls: { method: string; path: string; body: unknown }[] = []

beforeEach(() => {
  day = structuredClone(NOTHING)
  refuse = ''
  calls.length = 0
  sessionStorage.setItem('nexus', JSON.stringify({ base: 'http://127.0.0.1:1', token: 'key' }))
  vi.stubGlobal('fetch', vi.fn((url: string, init: RequestInit = {}) => {
    const path = url.replace(/^.*\/api/, '')
    const method = init.method ?? 'GET'
    const body = init.body ? (JSON.parse(init.body as string) as Record<string, string>) : null
    if (method !== 'GET') calls.push({ method, path, body })
    if (path.startsWith('/day/page/')) return Promise.resolve(new Response(null, { status: 204 }))
    if (refuse && method !== 'GET') return Promise.resolve(Response.json({ detail: refuse }, { status: 422 }))
    if (method === 'PUT' && path === '/day/mail') { day = { ...day, mail: { address: body!['address']!, ready: true } }; return Promise.resolve(Response.json({ ...day, unread: 3 })) }
    if (method === 'DELETE' && path === '/day/mail') day = { ...day, mail: NOTHING.mail }
    if (method === 'POST' && path === '/day/calendars') day = { ...day, calendars: [...day.calendars, { id: 'c1', name: 'University' }] }
    if (method === 'DELETE' && path === '/day/calendars/c1') day = { ...day, calendars: [] }
    if (method === 'PUT' && path === '/day/place') day = { ...day, place: 'Rabat' }
    return Promise.resolve(Response.json(day))
  }))
})

it('connects a mailbox with its address and an app password, and says that it opened', async () => {
  render(<YourDay />)
  await userEvent.click((await screen.findAllByRole('button', { name: 'Connect' }))[0]!)
  await userEvent.type(screen.getByLabelText('Address'), 'me@gmail.com')
  expect(screen.queryByLabelText('Mail server')).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'Open the page where it is made' }))
  await userEvent.type(screen.getByLabelText('App password'), 'abcd efgh ijkl mnop')
  await userEvent.click(screen.getAllByRole('button', { name: 'Connect' })[0]!)
  expect(await screen.findByText('me@gmail.com')).toBeDefined()
  expect(screen.getByText(/It opened: 3 unread this week/)).toBeDefined()
  expect(calls).toEqual([
    { method: 'POST', path: '/day/page/gmail', body: {} },
    { method: 'PUT', path: '/day/mail', body: { address: 'me@gmail.com', password: 'abcd efgh ijkl mnop', server: '' } },
  ])
  // The password is nowhere on the page any more, and the mailbox can be let go with one press.
  expect(screen.queryByLabelText('App password')).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'Disconnect' }))
  await waitFor(() => expect(screen.queryByText('me@gmail.com')).toBeNull())
})

it('says in the form what the service answered, and keeps what was typed', async () => {
  refuse = 'Gmail did not take it. It wants an app password.'
  render(<YourDay />)
  await userEvent.click((await screen.findAllByRole('button', { name: 'Connect' }))[0]!)
  await userEvent.type(screen.getByLabelText('Address'), 'me@gmail.com')
  await userEvent.type(screen.getByLabelText('App password'), 'my own password')
  await userEvent.click(screen.getAllByRole('button', { name: 'Connect' })[0]!)
  expect((await screen.findByRole('alert')).textContent).toBe(refuse)
  expect(screen.getByLabelText<HTMLInputElement>('App password').value).toBe('my own password')
})

it('says at once that a Hotmail address cannot be connected', async () => {
  render(<YourDay />)
  await userEvent.click((await screen.findAllByRole('button', { name: 'Connect' }))[0]!)
  await userEvent.type(screen.getByLabelText('Address'), 'me@hotmail.fr')
  expect(screen.getByText(/Microsoft lets no other program read/)).toBeDefined()
  expect(screen.queryByLabelText(/password/i)).toBeNull()
})

it('asks for the server only when the address does not say it', async () => {
  render(<YourDay />)
  await userEvent.click((await screen.findAllByRole('button', { name: 'Connect' }))[0]!)
  await userEvent.type(screen.getByLabelText('Address'), 'me@example.org')
  await userEvent.type(screen.getByLabelText('Password'), 'secret')
  await userEvent.type(screen.getByLabelText('Mail server'), 'imap.example.org')
  await userEvent.click(screen.getAllByRole('button', { name: 'Connect' })[0]!)
  await screen.findByText('me@example.org')
  expect(calls[0]!.body).toEqual({ address: 'me@example.org', password: 'secret', server: 'imap.example.org' })
})

it('connects a calendar by its secret address, and lets it go', async () => {
  day.mail = { address: 'me@gmail.com', ready: true }
  render(<YourDay />)
  await userEvent.click(await screen.findByRole('button', { name: 'Connect' }))
  await userEvent.type(screen.getByLabelText('Secret address in iCal format'), 'https://calendar.google.com/x/basic.ics')
  await userEvent.click(screen.getByRole('button', { name: 'Connect' }))
  expect(await screen.findByText('University')).toBeDefined()
  expect(screen.queryByLabelText('Secret address in iCal format')).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'Disconnect University' }))
  await waitFor(() => expect(screen.queryByText('University')).toBeNull())
})

it('keeps a city under the name it was found by', async () => {
  render(<YourDay />)
  await userEvent.type(await screen.findByLabelText('City'), 'rbat{Enter}')
  await waitFor(() => expect(screen.getByLabelText<HTMLInputElement>('City').value).toBe('Rabat'))
  expect(calls).toEqual([{ method: 'PUT', path: '/day/place', body: { name: 'rbat' } }])
})
