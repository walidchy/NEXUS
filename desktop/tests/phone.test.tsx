import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import jsQR from 'jsqr'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { QR } from '@/components/QR'
import Phone from '@/screens/Phone'
import type { PhoneLink, PhoneRow } from '@/lib/types'
import { receive, seePhone, useStore } from '@/state/store'

vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))

/** What a camera would see: the drawn squares, as light and dark points, read by a decoder that is not ours. */
function read(svg: Element): string | null {
  const cells = Number(svg.getAttribute('viewBox')?.split(' ')[2])
  const dark = new Set([...(svg.querySelector('path')?.getAttribute('d') ?? '').matchAll(/M(\d+) (\d+)h1v1h-1z/g)].map(([, x, y]) => `${x},${y}`))
  const scale = 4
  const side = cells * scale
  const pixels = new Uint8ClampedArray(side * side * 4)
  for (let y = 0; y < side; y += 1) {
    for (let x = 0; x < side; x += 1) {
      const shade = dark.has(`${Math.floor(x / scale)},${Math.floor(y / scale)}`) ? 0 : 255
      pixels.set([shade, shade, shade, 255], (y * side + x) * 4)
    }
  }
  return jsQR(pixels, side, side)?.data ?? null
}

describe('the code a phone reads from the screen', () => {
  it.each([
    'http://192.168.1.20:8723/4vWqg8dS2mXkPz0aBcDeFgHi',
    'https://192.168.1.20:8722/#0AB1-C2DE',
    'https://10.4.0.7:8722/#ZZZZ-9999',
  ])('says exactly %s to a camera', (address) => {
    render(<QR text={address} label="Code for the phone" />)
    const drawn = screen.getByRole('img', { name: 'Code for the phone' })
    expect(read(drawn)).toBe(address)
  })

  it('leaves the empty frame a camera needs around it', () => {
    const { container } = render(<QR text="https://192.168.1.20:8722/#0AB1-C2DE" label="Code" />)
    const svg = container.querySelector('svg')!
    const cells = Number(svg.getAttribute('viewBox')?.split(' ')[2])
    const places = [...(svg.querySelector('path')?.getAttribute('d') ?? '').matchAll(/M(\d+) (\d+)/g)].flatMap(([, x, y]) => [Number(x), Number(y)])
    expect(Math.min(...places)).toBe(4)
    expect(Math.max(...places)).toBe(cells - 5)
  })
})

/** A phone in the list of the service. */
const paired = (more: Partial<PhoneRow> = {}): PhoneRow => ({ id: 'phone_1', name: 'Walid’s iPhone', paired_at: '2026-12-26T12:00:00Z', seen_at: null, connected: false, may: [], ...more })

let revision = 0
/** Each state is later than the one before, as the service numbers them. */
const link = (more: Partial<PhoneLink> = {}): PhoneLink => ({
  revision: (revision += 1), enabled: true, state: 'on', problem: '', address: '192.168.1.20', port: 8722, card: 'Wi-Fi', exact: true, fingerprint: 'AB'.repeat(32), kept: true,
  phones: [], welcome: null, pairing: null, ...more,
})

describe('phone link in the window', () => {
  it('follows what the service says, word for word', () => {
    const phones = [paired({ connected: true })]
    receive({ type: 'phone.changed', at: '', data: link({ phones }) })
    expect(useStore.getState().phone).toMatchObject({ state: 'on', address: '192.168.1.20', phones: [{ name: 'Walid’s iPhone', connected: true }] })
    receive({ type: 'phone.changed', at: '', data: link({ enabled: false, state: 'off', address: null, card: null }) })
    expect(useStore.getState().phone).toMatchObject({ enabled: false, state: 'off', address: null })
  })

  it('does not let an answer that was on its way undo the news of a later change', () => {
    const answer = link()
    const news = link({ phones: [paired({ connected: true })] })
    receive({ type: 'phone.changed', at: '', data: news })
    expect(seePhone(answer)).toBe(true)
    expect(useStore.getState().phone?.phones).toHaveLength(1)
    expect(seePhone(undefined)).toBe(false)
    // After a restart the service counts from the beginning, and the window reads everything again.
    useStore.setState({ phone: null })
    seePhone({ ...answer, revision: 0 })
    expect(useStore.getState().phone?.revision).toBe(0)
  })
})

describe('the page of Phone Link in Settings', () => {
  const sent = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>()
  /** What the service answers with: the state after the change. The page shows that, and nothing it assumed. */
  let next: PhoneLink
  beforeEach(() => {
    sessionStorage.setItem('nexus', JSON.stringify({ base: 'http://127.0.0.1:1', token: 'key' }))
    sent.mockReset().mockImplementation((url, init) => Promise.resolve(
      init?.method === 'DELETE' && url.includes('/phones/') ? new Response(null, { status: 204 }) : Response.json(next),
    ))
    vi.stubGlobal('fetch', sent)
  })
  const calls = (): string[] => sent.mock.calls
    .map(([url, init]) => `${init?.method ?? 'GET'} ${url.replace(/^.*\/api/, '')}${init?.body && init.body !== '{}' ? ` ${init.body as string}` : ''}`)
    .filter((call) => call !== 'GET /phone')
  const show = async (state: PhoneLink): Promise<void> => {
    next = state
    useStore.setState({ phone: state })
    render(<Phone />)
    await waitFor(() => expect(sent).toHaveBeenCalled())
  }
  const status = (): string => screen.getByRole('status').textContent

  it('says what it opens before anything is on, and offers nothing else', async () => {
    await show(link({ enabled: false, state: 'off', address: null, card: null, fingerprint: null }))
    expect(screen.getByRole('switch', { name: 'Let a phone on this network reach NEXUS' }).getAttribute('aria-checked')).toBe('false')
    expect(screen.getByText(/nothing of NEXUS listens on the network/)).toBeDefined()
    expect(screen.getByText(/gives orders if you let it/)).toBeDefined()
    expect(screen.queryByRole('button', { name: 'Add a phone' })).toBeNull()
    expect(screen.queryByText('Certificate')).toBeNull()
    expect(calls()).toEqual([])
  })

  it('is turned on and off by the switch, and shows what the service then says', async () => {
    await show(link({ enabled: false, state: 'off', address: null, card: null }))
    next = link()
    await userEvent.click(screen.getByRole('switch'))
    await waitFor(() => expect(status()).toContain('Open at 192.168.1.20 on Wi-Fi, and only on this network. Anywhere else it stays closed.'))
    next = link({ enabled: false, state: 'off', address: null, card: null })
    await userEvent.click(screen.getByRole('switch'))
    await waitFor(() => expect(screen.getByRole('switch').getAttribute('aria-checked')).toBe('false'))
    expect(calls()).toEqual(['POST /phone/on', 'POST /phone/off'])
  })

  it('says so when a network is only known by its addresses', async () => {
    await show(link({ exact: false }))
    expect(status()).toContain('which NEXUS knows by its addresses only')
  })

  it.each([
    ['elsewhere', 'This is another network than the one where Phone Link was turned on. It stays closed here.', 'Use it on this network', 'POST /phone/on'],
    ['public', 'Windows treats this network as a public place, so Phone Link stays closed on it.', 'Open that page in Windows', 'POST /phone/network'],
    ['no_network', 'This computer is not on a home or office network right now.', null, null],
    ['port', 'Another program is using the port of Phone Link.', null, null],
  ] as const)('closed because of %s: it says why, what can be done, and no phone can be added', async (state, problem, way, call) => {
    await show(link({ state, problem, address: null, card: null }))
    expect(status()).toContain(problem)
    expect(screen.queryByRole('button', { name: 'Add a phone' })).toBeNull()
    const ways = within(screen.getByRole('status')).queryAllByRole('button')
    expect(ways.map((button) => button.textContent)).toEqual(way ? [way] : [])
    if (way) await userEvent.click(ways[0]!)
    expect(calls()).toEqual(call ? [call] : [])
  })

  it('warns when the key of the certificate will not outlive this start', async () => {
    await show(link({ kept: false }))
    expect(screen.getByText(/lasts until NEXUS closes/)).toBeDefined()
  })

  it('lists the paired phones with what each may do, and removes one only after a second click', async () => {
    await show(link({ phones: [paired({ connected: true, may: ['order'] }), paired({ id: 'phone_2', name: 'An old iPad' })] }))
    const rows = screen.getAllByRole('listitem')
    expect(rows.map((row) => row.textContent)).toEqual([expect.stringContaining('Walid’s iPhone'), expect.stringContaining('An old iPad')])
    expect(rows[0]?.textContent).toContain('Watching now')
    expect(rows[0]?.textContent).toContain('It sees what NEXUS is doing, and may give orders.')
    expect(rows[1]?.textContent).toContain('Not seen yet')
    expect(rows[1]?.textContent).toContain('It sees what NEXUS is doing, and nothing more.')
    await userEvent.click(within(rows[1]!).getByRole('button', { name: 'Remove' }))
    expect(calls()).toEqual([])
    await userEvent.click(within(rows[1]!).getByRole('button', { name: 'Remove' }))
    expect(calls()).toEqual(['DELETE /phone/phones/phone_2'])
  })

  it('lets a phone give orders, and takes that back, with one switch', async () => {
    await show(link({ phones: [paired()] }))
    const orders = screen.getByRole('switch', { name: 'Walid’s iPhone may give orders' })
    expect(orders.getAttribute('aria-checked')).toBe('false')
    expect(screen.getByText(/Anything else still needs a yes at this computer/)).toBeDefined()
    next = link({ phones: [paired({ may: ['order'] })] })
    await userEvent.click(orders)
    await waitFor(() => expect(orders.getAttribute('aria-checked')).toBe('true'))
    next = link({ phones: [paired()] })
    await userEvent.click(orders)
    await waitFor(() => expect(orders.getAttribute('aria-checked')).toBe('false'))
    expect(calls()).toEqual(['PATCH /phone/phones/phone_1 {"may":["order"]}', 'PATCH /phone/phones/phone_1 {"may":[]}'])
  })

  it('offers the switch for power only to a phone that gives orders, and says what it costs', async () => {
    await show(link({ phones: [paired(), paired({ id: 'phone_2', name: 'An old iPad', may: ['order'] })] }))
    expect(screen.queryByRole('switch', { name: 'Walid’s iPhone may switch this computer off' })).toBeNull()
    const power = screen.getByRole('switch', { name: 'An old iPad may switch this computer off' })
    expect(power.getAttribute('aria-checked')).toBe('false')
    expect(screen.getByText(/What is not saved in a program is lost then/)).toBeDefined()
    next = link({ phones: [paired({ id: 'phone_2', name: 'An old iPad', may: ['order', 'power'] })] })
    await userEvent.click(power)
    expect(await screen.findByText(/may give orders and switch this computer off\./)).toBeDefined()
    // Without orders there is no power either: one switch takes both back.
    await userEvent.click(screen.getByRole('switch', { name: 'An old iPad may give orders' }))
    expect(calls()).toEqual(['PATCH /phone/phones/phone_2 {"may":["order","power"]}', 'PATCH /phone/phones/phone_2 {"may":[]}'])
  })

  it('lets a phone exchange files, and says where they land and what it cannot do', async () => {
    await show(link({ phones: [paired({ may: ['order', 'power'] })] }))
    expect(screen.getByText(/lands in Downloads, in a folder called NEXUS\. It gets only a file that you ask NEXUS to give it/)).toBeDefined()
    next = link({ phones: [paired({ may: ['order', 'power', 'files'] })] })
    await userEvent.click(screen.getByRole('switch', { name: 'Walid’s iPhone may exchange files' }))
    expect(await screen.findByText(/and may give orders, switch this computer off, and exchange files\./)).toBeDefined()
    expect(calls()).toEqual(['PATCH /phone/phones/phone_1 {"may":["order","power","files"]}'])
  })

  it('adds a phone in two steps: the certificate with its fingerprint, then the code', async () => {
    await show(link())
    next = link({ welcome: { page: 'http://192.168.1.20:8723/ticket', seconds: 900 } })
    await userEvent.click(screen.getByRole('button', { name: 'Add a phone' }))
    expect(await screen.findByRole('img', { name: 'Code that opens the page with the certificate' })).toBeDefined()
    expect(screen.getByLabelText('Fingerprint of the certificate').textContent).toBe('AB'.repeat(32))
    next = link({ pairing: { state: 'open', page: 'https://192.168.1.20:8722/#0AB1-C2DE', code: '0AB1-C2DE', seconds: 120, tries: 5, request: null } })
    await userEvent.click(screen.getByRole('button', { name: 'It is trusted: next' }))
    expect((await screen.findByLabelText('Code to type on the phone')).textContent).toBe('0AB1-C2DE')
    expect(read(screen.getByRole('img', { name: 'Code that opens NEXUS on the phone' }))).toBe('https://192.168.1.20:8722/#0AB1-C2DE')
    expect(screen.getByText(/Nothing is paired until you have said yes here/)).toBeDefined()
    expect(calls()).toEqual(['POST /phone/welcome', 'DELETE /phone/welcome', 'POST /phone/pairing'])
  })

  it.each([
    [true, /Walid’s iPhone is paired\. It sees what NEXUS is doing, and may give orders\./],
    [false, /Walid’s iPhone is paired\. It sees what NEXUS is doing, and nothing more\./],
  ])('shows the six digits of a phone that asks, and pairs it only on the yes (orders: %s)', async (orders, told) => {
    const asked = { state: 'asked', page: 'https://192.168.1.20:8722/#0AB1-C2DE', code: '0AB1-C2DE', seconds: 120, tries: 5, request: { name: 'Walid’s iPhone', address: '192.168.1.50', digits: '493201' } } as const
    await show(link())
    next = link({ welcome: { page: 'http://192.168.1.20:8723/ticket', seconds: 900 } })
    await userEvent.click(screen.getByRole('button', { name: 'Add a phone' }))
    next = link({ pairing: asked })
    await userEvent.click(await screen.findByRole('button', { name: 'This phone already trusts this computer' }))
    const question = await screen.findByRole('alertdialog', { name: 'A phone asks to be paired' })
    expect(question.textContent).toContain('Walid’s iPhone gave the code and asks to be paired.')
    expect(within(question).getByLabelText('Six digits to compare').textContent).toBe('493 201')
    expect(question.textContent).toContain('only if they are these')
    // What it may do is on the screen before the yes, and one click changes it.
    const may = within(question).getByRole('switch', { name: 'It may give orders' })
    expect(may.getAttribute('aria-checked')).toBe('true')
    if (!orders) await userEvent.click(may)
    next = link({ pairing: { ...asked, state: 'paired' }, phones: [paired({ may: orders ? ['order'] : [] })] })
    await userEvent.click(within(question).getByRole('button', { name: 'They are the same: pair it' }))
    expect(await screen.findByText(told)).toBeDefined()
    expect(calls().at(-1)).toBe(`POST /phone/pairing/answer {"yes":true,"may":${orders ? '["order"]' : '[]'}}`)
  })

  it('makes a new certificate only after it has said what that costs', async () => {
    await show(link())
    await userEvent.click(screen.getByRole('button', { name: 'Make a new certificate…' }))
    expect(screen.getByText(/Every phone has to trust this computer again, and to be paired again/)).toBeDefined()
    expect(calls()).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: 'Make a new one' }))
    await waitFor(() => expect(calls()).toEqual(['POST /phone/certificate {"confirmed":true}']))
  })
})
