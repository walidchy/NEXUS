import { act, cleanup, render } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

/** What the page is told to draw with, in the place of a scene that needs a real graphics card. */
interface Given { preset: string; onLag: () => void; onFail: () => void }
let scene: Given | null = null
vi.mock('@/core/Scene', () => ({
  default: (given: Given) => {
    scene = given
    return null
  },
}))

/** A graphics card with this name, for every canvas from now on. */
const card = (name: string): void => {
  const gl = {
    getExtension: (wanted: string) => (wanted === 'WEBGL_debug_renderer_info' ? { UNMASKED_RENDERER_WEBGL: 1 } : wanted === 'WEBGL_lose_context' ? { loseContext: () => undefined } : {}),
    getParameter: () => name,
  }
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(((kind: string) => (kind === 'webgl2' ? gl : null)) as never)
}
/** Opens the core in a program that has just started, or once more in the same one. */
const open = async (small = false): Promise<string | undefined> => {
  const { Core } = await import('@/core/Core')
  await act(async () => {
    render(<Core phase="idle" small={small} />)
    await vi.dynamicImportSettled()
  })
  return drawn()
}
const drawn = (): string | undefined => {
  const renderer = document.querySelector<HTMLElement>('[data-renderer]')?.dataset['renderer']
  return renderer === 'scene' ? scene?.preset : renderer
}

/** The names as WebView2 gives them. The second one is what the machine of GitHub draws with. */
const IRIS = 'ANGLE (Intel, Intel(R) Iris(R) Xe Graphics (0x000046A8) Direct3D11 vs_5_0 ps_5_0, D3D11)'
const BASIC = 'ANGLE (Microsoft, Microsoft Basic Render Driver (0x0000008C) Direct3D11 vs_5_0 ps_5_0, D3D11)'

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  scene = null
})

describe('what draws the core', () => {
  it.each([
    [IRIS, 'balanced'],
    [BASIC, 'flat'],
    ['ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)', 'flat'],
    ['llvmpipe (LLVM 15.0.7, 256 bits)', 'flat'],
  ])('with %s', async (name, expected) => {
    card(name)
    expect(await open()).toBe(expected)
  })

  it('draws the same less often, then a smaller net, and never turns into another picture', async () => {
    card(IRIS)
    expect(await open()).toBe('balanced')
    act(() => scene?.onLag())
    expect(drawn()).toBe('steady')
    act(() => scene?.onLag())
    expect(drawn()).toBe('eco')
    act(() => scene?.onLag())
    expect(drawn()).toBe('least')
    act(() => scene?.onLag())
    expect(drawn()).toBe('least')
    // Another screen and back, and the next start of the program: it does not try again what was too much.
    cleanup()
    vi.resetModules()
    expect(await open()).toBe('least')
  })

  it('leaves the small one as it is, which has nothing below it', async () => {
    card(IRIS)
    expect(await open(true)).toBe('small')
    act(() => scene?.onLag())
    expect(drawn()).toBe('small')
  })

  it('looks the same on battery', async () => {
    card(IRIS)
    expect(await open()).toBe('balanced')
    const { useStore } = await import('@/state/store')
    act(() => useStore.setState({ vitals: [{ charging: false }] as never }))
    expect(drawn()).toBe('balanced')
  })

  it('comes back by itself after the graphics card was away for a moment', async () => {
    card(IRIS)
    expect(await open()).toBe('balanced')
    vi.useFakeTimers()
    act(() => scene?.onFail())
    expect(drawn()).toBe('flat')
    act(() => void vi.advanceTimersByTime(1600))
    vi.useRealTimers()
    expect(drawn()).toBe('balanced')
  })

  it('looks again at who draws after the graphics card went away', async () => {
    card(IRIS)
    expect(await open()).toBe('balanced')
    act(() => scene?.onFail())
    expect(drawn()).toBe('flat')
    // The driver has crashed, and Windows draws with its own from now on.
    cleanup()
    card(BASIC)
    expect(await open()).toBe('flat')
    // It came back.
    cleanup()
    vi.resetModules()
    card(IRIS)
    expect(await open()).toBe('balanced')
  })
})

describe('who draws, in words', () => {
  it('is the name of the graphics card, or that there is none', async () => {
    const { drawnBy } = await import('@/core/renderer')
    expect(drawnBy({ name: IRIS, processor: false, works: true, small: true })).toBe('The core is drawn by Intel(R) Iris(R) Xe Graphics.')
    expect(drawnBy({ name: 'Apple M2', processor: false, works: true, small: true })).toBe('The core is drawn by Apple M2.')
    expect(drawnBy({ name: 'Apple M2', processor: false, works: true, small: true }, 1.42)).toBe('The core is drawn by Apple M2, in 1.4 ms a picture.')
    expect(drawnBy({ name: BASIC, processor: true, works: false, small: false })).toContain('The processor draws this window')
    expect(drawnBy({ name: '', processor: false, works: false, small: false })).toContain('no 3D')
  })
})
