import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { reset } from '@/state/store'

// What a real window has and jsdom does not.
vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))
vi.stubGlobal('ResizeObserver', class { observe(): void { /* nothing is laid out */ } unobserve(): void { /* */ } disconnect(): void { /* */ } })
vi.stubGlobal('Path2D', class { moveTo(): void { /* nothing is drawn */ } lineTo(): void { /* */ } })
HTMLCanvasElement.prototype.getContext = () => null
Element.prototype.scrollIntoView = vi.fn()

afterEach(() => {
  cleanup()
  reset()
  vi.restoreAllMocks()
})
