import { act, render } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { type Aim, shell } from '@/lib/shell'
import { Ring } from '@/overlay/Overlay'

const aim = (more: Partial<Aim> = {}): Aim => ({ width: 215, height: 50, x: 105, y: 25, glides: true, number: 1, ...more })

it('draws the pointer at the place, and the ring around the thing', async () => {
  let told: (aim: Aim) => void = () => undefined
  const ends = vi.fn()
  vi.spyOn(shell, 'onAim').mockImplementation((act_) => { told = act_; return Promise.resolve(ends) })
  // A screen at 125 %: the shell counts the points of the screen, and the page its own.
  vi.stubGlobal('devicePixelRatio', 1.25)
  const { container, unmount } = render(<Ring />)
  expect(container.innerHTML).toBe('')
  act(() => told(aim()))
  const [ring, pointer] = [container.querySelector<HTMLElement>('[data-ring]')!, container.querySelector('svg')!]
  expect([ring.style.width, ring.style.height]).toEqual(['168px', '36px'])
  // The tip of the arrow is two points inside its picture.
  expect([pointer.style.left, pointer.style.top]).toEqual(['82px', '18px'])
  act(() => told(aim({ width: 32, number: 2 })))
  expect(container.querySelectorAll('[data-ring]')).toHaveLength(1)
  unmount()
  await vi.waitFor(() => expect(ends).toHaveBeenCalled())
  vi.stubGlobal('devicePixelRatio', 1)
})
