import { create } from 'zustand'
import { order, toast, useStore } from '@/state/store'
import { explain } from '@/state/store'
import { socket, speech } from './api'
import { levels, measure, silence } from './levels'
import type { Language, Message } from './types'

export type Ear = 'off' | 'opening' | 'ready' | 'hearing' | 'reading'

/** What the microphone and the speaker are doing. The levels themselves are in `levels`. */
export const useVoice = create<{ ear: Ear; mode: 'push' | 'wake' | null; awake: boolean; speaking: boolean; heard: string }>()(() => ({
  ear: 'off',
  mode: null,
  awake: false,
  speaking: false,
  heard: '',
}))
const set = useVoice.setState

type FromEar =
  | { type: 'ready'; mode: string }
  | { type: 'speech'; active: boolean }
  | { type: 'awake' }
  | { type: 'heard'; text: string; language: Language; seconds: number }
  | { type: 'nothing' }
  | { type: 'error'; message: string }

interface Open { line: WebSocket; stream: MediaStream; context: AudioContext; frame: number }
let open: Open | null = null

function close(): void {
  const { ear } = useVoice.getState()
  if (open) {
    cancelAnimationFrame(open.frame)
    for (const track of open.stream.getTracks()) track.stop()
    void open.context.close()
    open.line.onclose = null
    open.line.close()
  }
  open = null
  silence(levels.heard)
  if (ear !== 'off') set({ ear: 'off', mode: null, awake: false })
}

/** Turns the microphone off at once, whatever it was doing. */
export const hush = close

export async function listen(mode: 'push' | 'wake'): Promise<void> {
  close()
  hushVoice()
  set({ ear: 'opening', mode, heard: '', awake: false })
  let stream: MediaStream | null = null
  try {
    const { voice } = useStore.getState().settings ?? {}
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { ...(voice?.device ? { deviceId: { ideal: voice.device } } : {}), channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    })
    const context = new AudioContext({ sampleRate: 16_000 })
    await context.audioWorklet.addModule('/capture.js')
    const source = context.createMediaStreamSource(stream)
    const capture = new AudioWorkletNode(context, 'capture', { numberOfOutputs: 0 })
    const analyser = new AnalyserNode(context, { fftSize: 512, smoothingTimeConstant: 0.5 })
    source.connect(capture)
    source.connect(analyser)
    const line = await socket('/voice')
    line.binaryType = 'arraybuffer'
    const scratch = new Uint8Array(analyser.frequencyBinCount)
    const mine: Open = { line, stream, context, frame: 0 }
    open = mine
    const watch = (): void => {
      measure(analyser, levels.heard, scratch)
      mine.frame = requestAnimationFrame(watch)
    }
    watch()
    // While NEXUS speaks it does not listen to itself.
    capture.port.onmessage = ({ data }: MessageEvent<ArrayBuffer>) => {
      if (line.readyState === WebSocket.OPEN && !useVoice.getState().speaking) line.send(data)
    }
    line.onopen = () => line.send(JSON.stringify({ type: 'start', mode }))
    line.onclose = close
    line.onmessage = ({ data }) => receive(JSON.parse(String(data)) as FromEar, mode)
  } catch (error) {
    for (const track of stream?.getTracks() ?? []) track.stop()
    close()
    set({ ear: 'off', mode: null })
    const denied = error instanceof DOMException && error.name === 'NotAllowedError'
    const missing = error instanceof DOMException && error.name === 'NotFoundError'
    toast(denied ? 'The system does not let NEXUS use the microphone.' : missing ? 'No microphone is connected.' : explain(error), 'bad')
  }
}

function receive(message: FromEar, mode: 'push' | 'wake'): void {
  switch (message.type) {
    case 'ready':
      set({ ear: 'ready' })
      break
    case 'speech':
      set({ ear: message.active ? 'hearing' : 'reading' })
      break
    case 'awake':
      set({ awake: true })
      break
    case 'heard':
      set({ heard: message.text, awake: false, ear: mode === 'wake' ? 'ready' : 'reading' })
      if (mode === 'push') close()
      void order(message.text, 'voice')
      break
    case 'nothing':
      if (mode === 'push') {
        close()
        toast('I did not hear anything.')
      } else set({ ear: 'ready' })
      break
    case 'error':
      close()
      toast(message.message, 'bad')
      break
  }
}

/** The microphone button: press to speak, press again to finish early. */
export function toggleEar(): void {
  const { ear, mode } = useVoice.getState()
  if (ear === 'off' || mode === 'wake') void listen('push')
  else if (open && open.line.readyState === WebSocket.OPEN && ear !== 'reading') {
    set({ ear: 'reading' })
    open.line.send(JSON.stringify({ type: 'stop' }))
  } else close()
}

// -- the voice of NEXUS ----------------------------------------------------------------------

let playing: { source: AudioBufferSourceNode; frame: number } | null = null
let speaker: AudioContext | null = null
let turn = 0

export function hushVoice(): void {
  turn += 1
  if (playing) {
    cancelAnimationFrame(playing.frame)
    playing.source.onended = null
    playing.source.stop()
  }
  playing = null
  silence(levels.said)
  if (useVoice.getState().speaking) set({ speaking: false })
}

export async function speak(text: string, language: Language): Promise<void> {
  hushVoice()
  const mine = turn
  try {
    const sound = await speech(text, language)
    speaker ??= new AudioContext()
    if (speaker.state === 'suspended') await speaker.resume()
    const buffer = await speaker.decodeAudioData(sound)
    if (mine !== turn) return
    const source = new AudioBufferSourceNode(speaker, { buffer })
    const gain = new GainNode(speaker, { gain: useStore.getState().settings?.voice.volume ?? 0.9 })
    const analyser = new AnalyserNode(speaker, { fftSize: 1024, smoothingTimeConstant: 0.6 })
    source.connect(gain).connect(speaker.destination)
    source.connect(analyser)
    const scratch = new Uint8Array(analyser.frequencyBinCount)
    const current = { source, frame: 0 }
    playing = current
    const watch = (): void => {
      measure(analyser, levels.said, scratch)
      current.frame = requestAnimationFrame(watch)
    }
    watch()
    set({ speaking: true })
    source.onended = hushVoice
    source.start()
  } catch {
    // The answer is on the screen. A voice that does not work must not hide it.
    if (mine === turn) hushVoice()
  }
}

/** Reads an answer aloud when the question was spoken, or when the window is only the core. */
export function voiceAnswer(message: Message): void {
  const { settings, voice, messages, immersive } = useStore.getState()
  if (message.role !== 'nexus' || !settings?.voice.speak || !voice?.voice) return
  const asked = messages.findLast((other) => other.role === 'user')
  if (asked?.channel === 'voice' || immersive) void speak(message.text, message.language)
}
