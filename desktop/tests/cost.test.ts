import { describe, expect, it } from 'vitest'
import { Cost } from '@/core/cost'
import { costly } from '@/core/pose'

/** A graphics card that takes `took` milliseconds for every picture and tells that `later` questions afterwards. */
function card({ took, later = 0, timer = true }: { took: () => number; later?: number; timer?: boolean }) {
  const gl = { QUERY_RESULT_AVAILABLE: 1, QUERY_RESULT: 2, broken: false, open: 0, made: 0 }
  const queries: number[] = []
  return Object.assign(gl, {
    getExtension: () => (timer ? { TIME_ELAPSED_EXT: 3, GPU_DISJOINT_EXT: 4 } : null),
    getParameter: () => gl.broken,
    createQuery: () => ((gl.made += 1), (gl.open += 1), { id: queries.push(took()) - 1 }),
    beginQuery: () => undefined,
    endQuery: () => undefined,
    deleteQuery: () => void (gl.open -= 1),
    getQueryParameter: ({ id }: { id: number }, what: number) => (what === 1 ? queries.length - id > later : queries[id]! * 1e6),
  })
}
const cost = (gl: ReturnType<typeof card>): Cost => new Cost(gl as unknown as WebGL2RenderingContext)
const draw = (measured: Cost, pictures: number): number => {
  let drawn = 0
  for (let index = 0; index < pictures; index += 1) measured.of(() => (drawn += 1))
  return drawn
}

describe('what a picture costs the graphics card', () => {
  it('is the middle of several answers, and every picture is drawn', () => {
    let count = 0
    const measured = cost(card({ took: () => (count++ % 3 === 0 ? 40 : 2), later: 2 }))
    expect(measured.each).toBeNull()
    expect(draw(measured, 400)).toBe(400)
    expect(measured.each).toBe(2)
    expect(Cost.last).toBe(2)
  })

  it('is not known where the card does not say it, and the core is drawn all the same', () => {
    const measured = cost(card({ took: () => 2, timer: false }))
    expect(draw(measured, 200)).toBe(200)
    expect(measured.each).toBeNull()
  })

  it('does not count what was measured while the card changed its pace or the window its size', () => {
    const gl = card({ took: () => 2 })
    const measured = cost(gl)
    gl.broken = true
    draw(measured, 400)
    expect(measured.each).toBeNull()
    gl.broken = false
    draw(measured, 400)
    expect(measured.each).toBe(2)
    measured.forget()
    expect(measured.each).toBeNull()
    expect(gl.open).toBe(0)
  })

  it('asks no more when no answer comes', () => {
    const gl = card({ took: () => 2, later: Infinity })
    draw(cost(gl), 1000)
    expect(gl.made).toBe(4)
  })
})

describe('too much for a graphics card', () => {
  it.each([
    [1, false],
    [3.9, false],
    [4.5, true], // a quarter of every second while somebody talks
    [12, true],
  ])('%d ms for one picture', (each, much) => {
    expect(costly('balanced', each)).toBe(much)
  })
})
