import { render } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import Flat from '@/core/Flat'

it('draws the core again at once when its size changes, so it never goes blank', () => {
  const drawn: string[] = []
  const pen = new Proxy({}, {
    get: (_, name: string) => (name === 'createRadialGradient' ? () => ({ addColorStop: () => undefined }) : () => void drawn.push(name)),
    set: () => true,
  })
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(pen as unknown as RenderingContext)
  let resized = (): void => undefined
  vi.stubGlobal('ResizeObserver', class { constructor(tell: () => void) { resized = tell } observe(): void { /* told by hand, below */ } disconnect(): void { /* */ } })
  // No frame comes by itself: what is drawn here is drawn by the new size alone.
  vi.stubGlobal('requestAnimationFrame', () => 1)
  vi.stubGlobal('cancelAnimationFrame', () => undefined)

  render(<Flat phase="idle" around={[]} done={0} kept={0} preset="balanced" still={false} marks={{ current: new Map() }} />)
  expect(drawn).toEqual([])
  resized()
  expect(drawn[0]).toBe('setTransform')
  expect(drawn).toContain('clearRect')
  expect(drawn.filter((name) => name === 'arc').length).toBeGreaterThan(2)
})
