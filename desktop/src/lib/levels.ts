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
}
