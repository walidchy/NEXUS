/** Hands the microphone to the page in blocks of a tenth of a second, as 16-bit sound. */
class Capture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.block = new Int16Array(sampleRate / 10)
    this.filled = 0
  }

  process([input]) {
    const sound = input[0]
    if (!sound) return true
    for (const value of sound) {
      this.block[this.filled] = Math.max(-1, Math.min(1, value)) * 32767
      this.filled += 1
      if (this.filled === this.block.length) {
        const ready = this.block.slice()
        this.port.postMessage(ready.buffer, [ready.buffer])
        this.filled = 0
      }
    }
    return true
  }
}

registerProcessor('capture', Capture)
