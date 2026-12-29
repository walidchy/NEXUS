// Runs beside the page, on the thread of the sound: it hands on what the microphone hears, 2048 samples at a time.
'use strict'

class Ear extends AudioWorkletProcessor {
  constructor() {
    super()
    this.kept = new Float32Array(2048)
    this.at = 0
  }

  process([[sound]]) {
    for (const value of sound || []) {
      this.kept[this.at++] = value
      if (this.at < this.kept.length) continue
      this.port.postMessage(this.kept)
      this.at = 0
    }
    return true
  }
}

registerProcessor('ear', Ear)
