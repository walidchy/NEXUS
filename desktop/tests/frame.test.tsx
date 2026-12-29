import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'
import { TitleBar } from '@/components/Frame'
import type { PhoneLink } from '@/lib/types'
import { enterImmersive, showBar, useStore } from '@/state/store'
import { shell } from '@/lib/shell'

beforeEach(() => {
  localStorage.clear()
  useStore.setState({ link: 'live', firstRun: false, bar: true })
})

it('closes the side bar, and the name on top goes with it', async () => {
  const user = userEvent.setup()
  render(<TitleBar />)
  expect(screen.getByText('NEXUS')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Close the side bar (Ctrl B)' }))
  expect(useStore.getState().bar).toBe(false)
  expect(screen.queryByText('NEXUS')).toBeNull()
  expect(localStorage.getItem('nexus.bar')).toBe('closed')
  await user.click(screen.getByRole('button', { name: 'Open the side bar (Ctrl B)' }))
  expect(useStore.getState().bar).toBe(true)
})

it('never hides that somebody is watching', () => {
  showBar(false)
  useStore.setState({ watching: true, phone: { phones: [{ id: 'p', name: 'iPhone', connected: true }] } as unknown as PhoneLink })
  render(<TitleBar />)
  for (const told of ['Looking at the screen', 'iPhone is watching']) expect(screen.getByText(told).closest('.opacity-0')).toBeNull()
})

it('takes the whole screen for the core, and gives it back once', () => {
  const full = vi.spyOn(shell, 'fullScreen').mockResolvedValue()
  enterImmersive(true)
  enterImmersive(false)
  enterImmersive(false)
  expect(full.mock.calls).toEqual([[true], [false]])
})
