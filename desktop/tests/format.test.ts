import { describe, expect, it } from 'vitest'
import { bytes, percent, place, plural, span, time, took, when } from '@/lib/format'

describe('numbers and times', () => {
  it.each([[0, '0 B'], [999, '999 B'], [1500, '1.5 KB'], [532_517_120, '533 MB'], [2_741_000_000, '2.7 GB'], [270_553_174_016, '271 GB']])('writes %d bytes as %s', (value, text) => {
    expect(bytes(value)).toBe(text)
  })

  it('writes durations people understand', () => {
    expect([span(12), span(90), span(7800), span(200_000)]).toEqual(['12 s', '1 min', '2 h 10 min', '2 d 7 h'])
    expect(took('2026-12-24T20:00:00.000Z', '2026-12-24T20:00:00.443Z')).toBe('443 ms')
    expect(took('2026-12-24T20:00:00.000Z', '2026-12-24T20:00:03.800Z')).toBe('3.8 s')
    expect(took('2026-12-24T20:00:00.000Z', '2026-12-24T20:10:15.000Z')).toBe('10 min')
    expect(took(null, null)).toBe('')
  })

  it('says how long ago something happened', () => {
    const now = Date.parse('2026-12-24T20:00:00Z')
    expect(when(now - 5000, now)).toBe('now')
    expect(when(now - 12 * 60_000, now)).toBe('12 min ago')
    // A date that is none is left out. It must not take the screen down with it.
    expect([when('', now), when('undefined', now), when(Number.NaN, now), time('soon')]).toEqual(['', '', '', ''])
  })

  it('shortens a path without hiding its end', () => {
    expect(place('/home/walid/code/nexus')).toBe('~/code/nexus')
    expect(place('C:\\Users\\Walid\\code')).toBe('~\\code')
    expect(place(`/srv/${'deep/'.repeat(30)}file.txt`)).toMatch(/^….*file\.txt$/)
  })

  it('counts', () => {
    expect([plural(1, 'step'), plural(3, 'step'), percent(91.4)]).toEqual(['1 step', '3 steps', '91%'])
  })
})
