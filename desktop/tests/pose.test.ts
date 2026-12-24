import { describe, expect, it } from 'vitest'
import { LOOKS, MAX_SATELLITES, onOrbit, POSES, progress, satellites } from '@/core/pose'
import { PHASES } from '@/lib/types'
import { plan, step } from './samples'

describe('the core', () => {
  it('has its own look for every phase of the service', () => {
    const looks = PHASES.map((phase) => JSON.stringify(POSES[phase]))
    expect(new Set(looks).size).toBe(PHASES.length)
  })

  it('shows one satellite for each real step, further out when it waits for others', () => {
    const found = satellites(plan([step('a'), step('b', { needs: ['a'] }), step('c', { needs: ['a', 'b'] }), step('d')]))
    expect(found.map(({ number, orbit, needs }) => ({ number, orbit, needs }))).toEqual([
      { number: 1, orbit: 0, needs: [] },
      { number: 2, orbit: 1, needs: [0] },
      { number: 3, orbit: 2, needs: [0, 1] },
      { number: 4, orbit: 0, needs: [] },
    ])
  })

  it('survives a plan with a loop and one that is too long', () => {
    expect(satellites(plan([step('a', { needs: ['b'] }), step('b', { needs: ['a'] })]))).toHaveLength(2)
    expect(satellites(plan(Array.from({ length: 30 }, (_, index) => step(`s${index}`))))).toHaveLength(MAX_SATELLITES)
  })

  it('counts as progress only what was verified', () => {
    expect(progress(plan([step('a', { state: 'done' }), step('b', { state: 'already' }), step('c', { state: 'running' }), step('d', { state: 'failed' })]))).toBe(0.5)
    expect(progress(null)).toBe(0)
  })

  it('keeps satellites outside the core and inside the picture', () => {
    for (let orbit = 0; orbit < 4; orbit += 1)
      for (let time = 0; time < 60; time += 3.7) {
        const [x, y, z] = onOrbit({ orbit, angle: orbit }, time)
        expect(Math.hypot(x, y, z)).toBeGreaterThan(1.4)
        expect(Math.hypot(x, y, z)).toBeLessThan(2.2)
      }
  })

  it('pulls hardest towards the step that is running', () => {
    expect(Math.max(...Object.values(LOOKS).map(({ pull }) => pull))).toBe(LOOKS.running.pull)
    expect(LOOKS.waiting.css).toContain('amber')
    expect(LOOKS.failed.css).toContain('red')
  })
})
