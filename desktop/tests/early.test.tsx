import { act, render } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { shell } from '@/lib/shell'
import { Overlay } from '@/overlay/Overlay'
import { small } from '@/overlay/window'
import { useStore } from '@/state/store'

vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))
vi.mock('@/core/Core', () => ({ Core: () => null }))
vi.mock('@/state/store', async (original) => ({ ...(await original<typeof import('@/state/store')>()), start: vi.fn(), stop: vi.fn() }))
// As in the program: the window is made long before anybody needs it.
vi.mock('@/lib/api', async (original) => ({ ...(await original<typeof import('@/lib/api')>()), inTauri: true }))

const stage = (): string | undefined => document.querySelector<HTMLElement>('[data-overlay]')?.dataset['overlay']

/** The page begins, and is told what the shell wanted of it before it could listen. */
async function begins(missed: string | null): Promise<string[]> {
  const order: string[] = []
  vi.spyOn(shell, 'on').mockImplementation((event) => { order.push(event); return Promise.resolve(() => undefined) })
  vi.spyOn(small, 'begun').mockImplementation(() => { order.push('begun'); return Promise.resolve(missed) })
  vi.spyOn(small, 'fit').mockResolvedValue()
  useStore.setState({ link: 'live', phase: 'idle' })
  render(<Overlay />)
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)) })
  return order
}

it('a small window that nobody has called yet shows nothing, and says that it listens', async () => {
  expect(await begins(null)).toEqual(['overlay', 'called', 'dismiss', 'begun'])
  expect(stage()).toBe('away')
})

it.each(['called', 'overlay'])('one that was wanted (%s) before its page began comes all the same', async (word) => {
  await begins(word)
  expect(stage()).toBe('here')
})
