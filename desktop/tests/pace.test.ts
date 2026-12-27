import { describe, expect, it } from 'vitest'
import { watch } from '@/core/pace'

/** Turns that come every `gap` milliseconds, for so many seconds. */
const run = (slow: (now: number) => boolean, gap: number, seconds: number, from = 1000): boolean => {
  let found = false
  for (let now = from; now < from + seconds * 1000; now += gap) found = slow(now) || found
  return found
}

describe('a computer that is too slow for the whole net', () => {
  it('is found within a few seconds, and one that keeps up is left alone', () => {
    expect(run(watch(), 1000 / 60, 30)).toBe(false)
    expect(run(watch(), 33, 6)).toBe(true)
  })

  it('is not one that was slow while the window opened, or away for a while', () => {
    const slow = watch()
    expect(run(slow, 90, 0.9)).toBe(false)
    expect(run(slow, 16, 2, 2000)).toBe(false)
    expect(run(slow, 400, 10, 5000)).toBe(false)
    expect(run(slow, 16, 10, 20_000)).toBe(false)
  })
})
