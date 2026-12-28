import { describe, expect, it } from 'vitest'
import { watch } from '@/core/pace'
import { PRESETS } from '@/core/pose'

/** Turns that come every `gap` milliseconds, for so many seconds. */
const run = (slow: (now: number) => boolean, gap: number, seconds: number, from = 1000): boolean => {
  let found = false
  for (let now = from; now < from + seconds * 1000; now += gap) found = slow(now) || found
  return found
}

describe('a computer that is too slow for the whole net', () => {
  const { lag } = PRESETS.balanced

  it('is found within a few seconds, and one that keeps up is left alone', () => {
    expect(run(watch(lag), 1000 / 60, 30)).toBe(false)
    expect(run(watch(lag), 33, 6)).toBe(true)
  })

  it('is found too when one picture takes it longer than a window takes to come back', () => {
    expect(run(watch(lag), 400, 10)).toBe(true)
    expect(run(watch(lag), 1500, 20)).toBe(true)
  })

  it('is not one that was slow while the window opened, or away for a while', () => {
    const slow = watch(lag)
    expect(run(slow, 90, 0.9)).toBe(false)
    expect(run(slow, 16, 2, 2000)).toBe(false)
    // Ten minutes without a turn, two long pictures while a program opens, and then it goes on as before.
    expect(run(slow, 400, 0.8, 604_000)).toBe(false)
    expect(run(slow, 16, 10, 604_816)).toBe(false)
  })
})

describe('one that is too slow for the smaller net as well', () => {
  const { lag } = PRESETS.eco

  it('is not one whose screen shows thirty pictures a second, or that was busy for some seconds', () => {
    expect(run(watch(lag), 33, 30)).toBe(false)
    const slow = watch(lag)
    expect(run(slow, 16, 6)).toBe(false)
    expect(run(slow, 90, 5, 7000)).toBe(false)
    expect(run(slow, 16, 10, 12_000)).toBe(false)
  })

  it('is found when it goes on like that', () => {
    expect(run(watch(lag), 66, 15)).toBe(true)
    expect(run(watch(lag), 600, 20)).toBe(true)
  })
})
