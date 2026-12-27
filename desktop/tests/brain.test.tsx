import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { BetterMind } from '@/components/Brain'
import { api } from '@/lib/api'
import type { Mind } from '@/lib/types'
import { useStore } from '@/state/store'

const mind: Mind = {
  provider: 'local', label: 'Built-in · Balanced', private: true, ready: true, awake: false, key_saved: false,
  suited: { pack: 'mind-quick', context: 8192, why: '' }, better: { pack: 'mind-quick', bytes: 2_620_370_976 },
}

beforeEach(() => useStore.setState({ mind, downloads: {} }))

it('offers the better model once, gets it with one press, and shows how far it is', async () => {
  const asked = vi.spyOn(api, 'post').mockResolvedValue({})
  render(<BetterMind />)
  expect(screen.getByText(/answers faster and understands more/).textContent).toContain('2.6 GB')
  fireEvent.click(screen.getByRole('button', { name: 'Get it' }))
  expect(asked).toHaveBeenCalledWith('/downloads/mind-quick')
  act(() => useStore.setState({ downloads: { 'mind-quick': { state: 'downloading', done: 1_310_000_000, total: 2_620_370_976 } } }))
  expect(screen.getByText('1.3 GB of 2.6 GB')).toBeTruthy()
  // It has arrived, and NEXUS thinks with it.
  act(() => useStore.setState({ mind: { ...mind, better: null } }))
  await waitFor(() => expect(screen.queryByRole('group', { name: 'A better model' })).toBeNull())
})

it('says why it did not arrive, and tries again', () => {
  const asked = vi.spyOn(api, 'post').mockResolvedValue({})
  useStore.setState({ downloads: { 'mind-quick': { state: 'failed', error: 'The download stopped. Check the connection and try again.' } } })
  render(<BetterMind />)
  expect(screen.getByText(/The download stopped/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(asked).toHaveBeenCalledWith('/downloads/mind-quick')
})

it('is quiet for whoever has the right one, and after “later”', async () => {
  useStore.setState({ mind: { ...mind, better: null } })
  const { unmount } = render(<BetterMind />)
  expect(screen.queryByRole('group')).toBeNull()
  unmount()
  useStore.setState({ mind })
  render(<BetterMind />)
  fireEvent.click(screen.getByRole('button', { name: 'Later' }))
  await waitFor(() => expect(screen.queryByRole('group')).toBeNull())
})
