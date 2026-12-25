import { describe, expect, it } from 'vitest'
import { PRESETS } from '@/core/pose'
import { along, HULL, NEAR, weave } from '@/core/web'

const reach = (point: readonly number[]): number => Math.hypot(...point)

describe('the web of the core', () => {
  it('is the same on every start', () => {
    expect(weave(150)).toEqual(weave(150))
  })

  it('has nodes on three shells, and seven large ones around the sun', () => {
    const { nodes } = weave(150)
    expect(nodes.every(({ at }) => at.every(Number.isFinite))).toBe(true)
    expect(Math.max(...nodes.map(({ at }) => reach(at)))).toBeLessThan(HULL * 1.06)
    expect(Math.min(...nodes.map(({ at }) => reach(at)))).toBeGreaterThan(NEAR * 0.94)
    const large = nodes.filter((node) => node.large)
    expect(large).toHaveLength(7)
    expect(large.every((node) => node.warm === 1)).toBe(true)
    // They stand all around the sun, not in one place: some above it and some below.
    expect(large.some(({ at }) => at[1] > 0.2)).toBe(true)
    expect(large.some(({ at }) => at[1] < -0.2)).toBe(true)
  })

  it('joins them with threads that never pass through the sun', () => {
    const { threads } = weave(150)
    expect(threads.length).toBeGreaterThan(400)
    for (const thread of threads) {
      for (let piece = 0; piece <= thread.pieces; piece += 1) {
        const point = along(thread, piece / thread.pieces)
        expect(point.every(Number.isFinite)).toBe(true)
        expect(reach(point)).toBeGreaterThan(0.3)
        expect(reach(point)).toBeLessThan(HULL * 1.12)
      }
    }
    expect(new Set(threads.map(({ from, to }) => [from.join(), to.join()].sort().join('>'))).size).toBe(threads.length)
  })

  it('stays small enough for a laptop without a graphics card of its own', () => {
    const pieces = (count: number): number => weave(count).threads.reduce((sum, thread) => sum + thread.pieces, 0)
    expect(pieces(PRESETS.eco.nodes)).toBeLessThan(4000)
    expect(pieces(PRESETS.balanced.nodes)).toBeLessThan(6500)
    expect(pieces(PRESETS.high.nodes)).toBeLessThan(9500)
  })
})
