import { describe, expect, it } from 'vitest'
import { HEART, join, MOST_MEMORIES, reach, RIM, weave } from '@/core/net'
import { PRESETS } from '@/core/pose'

const net = weave(PRESETS.balanced.nodes)

describe('the net of the core', () => {
  it('is the same on every start', () => {
    expect(weave(PRESETS.eco.nodes)).toEqual(weave(PRESETS.eco.nodes))
  })

  it('leaves the heart its own room, and only feelers reach past the rim', () => {
    expect(net.nodes).toHaveLength(PRESETS.balanced.nodes)
    for (const { at } of net.nodes.slice(1)) {
      expect(at.every(Number.isFinite)).toBe(true)
      expect(reach(at)).toBeGreaterThan(HEART)
      expect(reach(at)).toBeLessThan(RIM)
    }
    const far = net.curves.filter(({ to }) => reach(to) > RIM)
    expect(far.length).toBeGreaterThan(0)
    expect(far.every(({ kind }) => kind === 'feeler')).toBe(true)
  })

  it('joins each pair once, and nearly every node to the heart', () => {
    const names = net.threads.map(({ from, to }) => [from, to].sort((a, b) => a - b).join('-'))
    expect(new Set(names).size).toBe(names.length)
    const most = Math.max(...net.nodes.map(({ hops }) => hops[0]))
    expect(net.nodes.filter(({ hops }) => hops[0] < most).length / net.nodes.length).toBeGreaterThan(0.97)
  })

  it('counts the way of a word in threads: neighbours are never more than one apart', () => {
    const joined = net.threads.filter(({ from }) => net.nodes[from]!.hops[0] < 15)
    for (const { from, to, leads } of joined) {
      const by = Math.abs(net.nodes[from]!.hops[0] - net.nodes[to]!.hops[0])
      expect(by).toBeLessThanOrEqual(1)
      expect(leads).toBe(by === 1)
    }
  })

  it('has a place for every memory, and a way to it that starts at the heart and follows real threads', () => {
    expect(net.trails.length).toBeGreaterThan(MOST_MEMORIES * 0.7)
    const threads = new Set(net.threads.flatMap(({ from, to }) => [`${from}-${to}`, `${to}-${from}`]))
    net.trails.forEach((trail, memory) => {
      expect(trail[0]).toBe(0)
      expect(net.nodes[trail.at(-1)!]!.memory).toBe(memory)
      trail.slice(1).forEach((node, index) => expect(threads.has(`${trail[index]!}-${node}`)).toBe(true))
    })
  })

  it('stays small enough for a laptop without a graphics card of its own', () => {
    const lines = (count: number): number => { const { threads, curves } = weave(count); return threads.length + curves.length }
    expect(lines(PRESETS.small.nodes)).toBeLessThan(900)
    expect(lines(PRESETS.eco.nodes)).toBeLessThan(6000)
    expect(lines(PRESETS.balanced.nodes)).toBeLessThan(9500)
  })

  it('finds the nearest neighbours only within reach', () => {
    expect(join([[0, 0, 0], [0.1, 0, 0], [5, 0, 0]], () => 3, 0.5)).toEqual([[0, 1]])
  })
})
