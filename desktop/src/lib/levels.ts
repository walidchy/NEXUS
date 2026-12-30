/**
 * How loud things are right now, read by the scene on every frame. It lives outside React on
 * purpose: sixty changes a second are drawing, not state.
 */
export const BANDS = 16

export const levels = {
  /** The microphone, from low to high voices, 0 to 1. */
  heard: new Float32Array(BANDS),
  /** The voice of NEXUS. */
  said: new Float32Array(BANDS),
}

export function measure(analyser: AnalyserNode, into: Float32Array, scratch: Uint8Array<ArrayBuffer>): void {
  analyser.getByteFrequencyData(scratch)
  const nyquist = analyser.context.sampleRate / 2
  for (let band = 0; band < BANDS; band += 1) {
    // 80 Hz to 6 kHz in equal musical steps: where speech is.
    const low = Math.floor(((80 * 75 ** (band / BANDS)) / nyquist) * scratch.length)
    const high = Math.max(low + 1, Math.ceil(((80 * 75 ** ((band + 1) / BANDS)) / nyquist) * scratch.length))
    let sum = 0
    for (let index = low; index < high; index += 1) sum += scratch[index] ?? 0
    into[band] = Math.max(0, sum / (high - low) / 255 - 0.12) / 0.88
  }
}

export function silence(which: Float32Array): void {
  which.fill(0)
  shows.delete(which)
}

/** Rows of bands the service measured, one every 40 ms, shown at the pace they were heard. */
const shows = new Map<Float32Array, { rows: number[][]; from: number }>()
let showing = 0

/** `after` is how many seconds from now they are heard: what is said right behind something else is told before its turn. */
export function show(into: Float32Array, rows: number[][], after = 0): void {
  if (!rows.length) return silence(into)
  const now = performance.now()
  const before = shows.get(into)
  if (before && after > 0) {
    const at = Math.max(0, Math.round((now + after * 1000 - before.from) / 40))
    const until = Array.from({ length: at }, (_, index) => before.rows[index] ?? [])
    shows.set(into, { rows: [...until, ...rows], from: before.from })
  } else {
    shows.set(into, { rows, from: now + after * 1000 })
  }
  if (!showing) showing = requestAnimationFrame(step)
}

function step(now: number): void {
  for (const [into, { rows, from }] of shows) {
    const row = rows[Math.floor((now - from) / 40)]
    if (row) for (let band = 0; band < BANDS; band += 1) into[band] = (row[band] ?? 0) / 99
    // A little longer than the rows last: the next ones are usually on their way.
    else if (now - from > rows.length * 40 + 120) silence(into)
  }
  showing = shows.size ? requestAnimationFrame(step) : 0
}
