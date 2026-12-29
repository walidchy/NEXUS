// Talking with NEXUS from the phone. What is said goes to the computer as sound, becomes text there and is forgotten.
// The answer comes back as sound, piece by piece, in the voice NEXUS has at the desk. The microphone is open only
// while the page says that it listens: not while NEXUS thinks or speaks, and never when the page is out of sight.
'use strict'

/** What a microphone may run at, as the computer takes it. */
const SPEEDS = [16000, 22050, 24000, 32000, 44100, 48000]
/** Seconds: after which a silence is a pause, in which somebody has to begin, and that one order may last. */
const [PAUSE, BEGIN, LONGEST] = [0.55, 7, 29]
/** The silence that ends a sentence when the computer could not say how long it should be, and while it still reads:
 * the first time it has to fetch its hearing from the disk. */
const [USUAL, READING] = [1.6, 4]
const TELLS = {
  idle: 'Touch to speak',
  opening: 'One moment…',
  listening: 'Listening',
  reading: 'Reading what you said',
  working: 'Working',
  speaking: 'Speaking',
}
const TOUCHES = { idle: 'Speak', opening: 'One moment', listening: 'I am done, send it', reading: 'One moment', working: 'Say something else', speaking: 'Interrupt and speak' }
const FAILS = {
  NotAllowedError: 'This phone did not allow the microphone. Close this page and open it again, or allow it in the settings of the browser.',
  NotFoundError: 'This phone has no microphone that the page may use.',
  speed: 'The microphone of this phone runs at a speed that NEXUS cannot read.',
  nobody: 'Nothing was heard.',
  0: 'The computer did not answer.',
  401: 'This phone is no longer paired.',
  403: 'This phone may only watch now. It was changed at the computer.',
  429: 'That was a lot at once. Wait a moment.',
  503: 'NEXUS has no hearing yet. Get it at the computer: Settings, Voice.',
}

/** The one sound system of this page. A phone lets it sound only after a touch. */
let audio = null
/** The talk that goes on, or nothing. */
let talk = null

const canTalk = () => Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.AudioWorkletNode)

/** An iPhone sends sound to its loudspeaker, also when it is set to silent, only if it knows what the sound is for. */
function route(kind) {
  if (navigator.audioSession) navigator.audioSession.type = kind
}

function tell(state, words) {
  talk.state = state
  $('app').dataset.talk = state
  $('talk-state').textContent = TELLS[state]
  if (words !== undefined) $('talk-words').textContent = words
  $('mic').setAttribute('aria-label', TOUCHES[state])
  if (state !== 'listening' && state !== 'speaking') loud(0)
}

/** How loud it is, from 0 to 1: the core moves with whoever speaks. */
function loud(value) {
  for (const change of cores) change.loud(value)
}

// -- the way of a talk ------------------------------------------------------------------------------

/** The button. It begins, ends a sentence at once, or interrupts. */
function touch() {
  if (!talk) {
    audio = audio || new AudioContext()
    talk = { state: '', order: '', told: 0, before: [], heard: '', silent: false, turn: new AbortController() }
    $('talk').hidden = false
    fit()
  }
  void audio.resume()
  if (talk.state === 'listening') return void finish(talk)
  if (talk.state === 'opening' || talk.state === 'reading') return
  void send('/listen', {})
  void listen(talk)
}

/** Leave the talk. What NEXUS is doing goes on, and its answer is in the conversation. */
function leave() {
  if (!talk) return
  hush(talk)
  closeMicrophone(talk)
  loud(0)
  talk = null
  delete $('app').dataset.talk
  $('talk').hidden = true
  $('talk-words').textContent = $('talk-heard').textContent = ''
  $('mic').setAttribute('aria-label', 'Talk to NEXUS')
  atEnd = true
  fit()
}

/** Not a word more, and nothing that is still on its way. */
function hush(mine) {
  mine.turn.abort()
  mine.turn = new AbortController()
  for (const sound of mine.sounds || []) sound.stop()
  mine.sounds = new Set()
}

function closeMicrophone(mine) {
  if (!mine.microphone) return
  const { stream, nodes } = mine.microphone
  mine.microphone = null
  for (const track of stream.getTracks()) track.stop()
  for (const node of nodes) node.disconnect()
}

function idle(mine, words) {
  if (talk !== mine) return
  closeMicrophone(mine)
  tell('idle', words)
}

// -- listening --------------------------------------------------------------------------------------

/** Open the microphone. `again` is for a talk that goes on by itself: if nobody says anything, it is over. */
async function listen(mine, again = false) {
  hush(mine)
  const { signal } = mine.turn
  tell('opening', '')
  $('talk-heard').textContent = ''
  route('play-and-record')
  let stream = null
  try {
    if (!audio.hasEar) await audio.audioWorklet.addModule('/ear.js')
    audio.hasEar = true
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
  } catch (error) {
    console.warn(error)
    return signal.aborted ? undefined : idle(mine, FAILS[error.name] || 'The microphone did not open.')
  }
  if (signal.aborted) return stream.getTracks().forEach((track) => track.stop())
  if (!SPEEDS.includes(audio.sampleRate)) return idle(mine, FAILS.speed)
  const [voice, ear, nowhere] = [audio.createMediaStreamSource(stream), new AudioWorkletNode(audio, 'ear'), audio.createGain()]
  nowhere.gain.value = 0
  voice.connect(ear).connect(nowhere).connect(audio.destination)
  mine.microphone = { stream, nodes: [voice, ear, nowhere] }
  mine.order = base64(crypto.getRandomValues(new Uint8Array(18)))
  mine.sentence = { again, blocks: [], lasted: 0, spoken: 0, silent: 0, from: -1, floor: -60, wait: USUAL, asked: false, read: false }
  ear.port.onmessage = ({ data }) => hear(mine, data)
  tell('listening')
}

/** One block of sound: is it speech, has the sentence begun, and has it ended? */
function hear(mine, block) {
  const sentence = mine.sentence
  if (talk !== mine || mine.state !== 'listening') return
  const lasts = block.length / audio.sampleRate
  const level = 10 * Math.log10(block.reduce((sum, value) => sum + value * value, 0) / block.length + 1e-9)
  // The noise of the room: it is followed down at once, and up only slowly, because words are loud as well.
  sentence.floor += level < sentence.floor ? (level - sentence.floor) / 2 : Math.min(level - sentence.floor, 1.5 * lasts)
  sentence.blocks.push(block)
  sentence.lasted += lasts
  loud(Math.min(1, Math.max(0, (level + 52) / 34)))
  if (level > Math.max(sentence.floor + 10, -48)) {
    // Whoever goes on speaking has not finished: what the computer said about the last pause counts no more.
    Object.assign(sentence, { spoken: sentence.spoken + lasts, silent: 0, asked: false, read: false, wait: USUAL })
    if (sentence.from < 0 && sentence.spoken > 0.15) sentence.from = Math.max(0, sentence.lasted - sentence.spoken - 0.5)
  } else {
    sentence.silent += lasts
    if (sentence.from < 0 && sentence.silent > 0.3) sentence.spoken = 0
  }
  if (sentence.from < 0) {
    if (sentence.lasted > BEGIN) sentence.again ? leave() : idle(mine, FAILS.nobody)
  } else if (sentence.lasted > LONGEST) void finish(mine)
  else if (sentence.silent > PAUSE && !sentence.asked) void ponder(mine, sentence)
  else if (sentence.silent > sentence.wait) void finish(mine)
}

/** From half a second before the first word to a little after the last, in samples of 16 bits. */
function spoken({ blocks, from, lasted, silent }) {
  const all = new Float32Array(blocks.reduce((sum, block) => sum + block.length, 0))
  let at = 0
  for (const block of blocks) {
    all.set(block, at)
    at += block.length
  }
  const kept = from < 0 ? all : all.subarray(Math.round(from * audio.sampleRate), Math.round((lasted - Math.max(0, silent - 0.5)) * audio.sampleRate))
  const samples = new Int16Array(kept.length)
  for (let index = 0; index < kept.length; index += 1) samples[index] = Math.max(-1, Math.min(1, kept[index])) * 32767
  return samples.buffer
}

/** A pause. The computer reads what was said so far, and says how long the silence has to be before that was all. */
async function ponder(mine, sentence) {
  Object.assign(sentence, { asked: true, wait: READING })
  const { signal } = mine.turn
  const said = sentence.spoken
  // Something else may have been said since. Then this was not the end.
  const still = () => mine.sentence === sentence && mine.state === 'listening' && sentence.spoken === said
  try {
    const answer = await ask('POST', `/pause/${mine.order}/${audio.sampleRate}`, spoken(sentence), signal)
    const { heard, wait } = answer.ok ? await answer.json() : { heard: null, wait: USUAL }
    if (heard && mine.sentence === sentence && mine.state === 'listening') $('talk-words').textContent = heard
    if (!still()) return
    if (heard !== '') Object.assign(sentence, { wait: Math.max(wait, PAUSE), read: Boolean(heard) })
    // A cough, or a door: nobody has said anything yet.
    else Object.assign(sentence, { from: -1, spoken: 0, blocks: [], lasted: Math.min(sentence.lasted, BEGIN - 3) })
  } catch (error) {
    if (signal.aborted) return
    console.warn(error)
    if (still()) sentence.wait = USUAL
  }
}

/** The sentence is finished, by a silence or by a touch. The computer does what it says. */
async function finish(mine) {
  const { sentence } = mine
  const { signal } = mine.turn
  // What was read at the last pause was all of it, unless more was said since.
  const sound = sentence.read && sentence.asked ? '' : spoken(sentence)
  closeMicrophone(mine)
  tell('reading')
  mine.before = (picture.said || []).map((line) => line.id)
  let status = 0
  for (let attempt = 0; attempt < 3 && !signal.aborted; attempt += 1) {
    if (attempt) await pause(attempt * 1200)
    try {
      const answer = await ask('POST', `/speak/${mine.order}/${audio.sampleRate}`, sound, signal)
      status = answer.status
      if (answer.ok) return void heard(mine, await answer.json())
      if (status !== 429) break
    } catch (error) {
      if (!signal.aborted) console.warn(error)
    }
  }
  if (!signal.aborted) idle(mine, FAILS[status] || `The computer answered ${status}.`)
}

function heard(mine, said) {
  if (talk !== mine) return
  if (said.state === 'bye') return leave()
  if (said.state === 'nothing') return void listen(mine, true)
  $('talk-heard').textContent = said.heard
  tell('working', '')
  void answerAloud(mine, mine.order, 0)
}

// -- the answer -------------------------------------------------------------------------------------

/** Play the answer to an order, from this piece on. While one is heard the next is fetched. */
async function answerAloud(mine, order, number) {
  const { signal } = mine.turn
  let [until, state] = [0, 'wait']
  try {
    while (!signal.aborted) {
      const answer = await ask('GET', `/sound/${order}/${number}`, '', signal)
      if (!answer.ok) break
      if (answer.headers.get('content-type') === 'application/json') {
        state = (await answer.json()).state
        if (state === 'wait') continue
        break
      }
      const sound = await audio.decodeAudioData(await answer.arrayBuffer())
      if (signal.aborted) return
      if (mine.state !== 'speaking') {
        route('playback')
        tell('speaking')
      }
      until = play(mine, sound, Math.max(audio.currentTime + 0.04, until))
      number += 1
      while (!signal.aborted && until - audio.currentTime > sound.duration + 0.3) await pause(60)
    }
    while (!signal.aborted && until > audio.currentTime) await pause(40)
  } catch (error) {
    if (signal.aborted) return
    console.warn(error)
  }
  if (signal.aborted) return
  // A step waits for a yes. It can be touched, and what is easy to undo can be allowed with a word.
  mine.open = state === 'asks' ? { order, number } : null
  void listen(mine, state !== 'asks')
}

/** Returns when it will have been heard. */
function play(mine, sound, at) {
  const [voice, meter] = [audio.createBufferSource(), audio.createAnalyser()]
  const heights = new Float32Array(1024)
  meter.fftSize = 1024
  voice.buffer = sound
  voice.connect(meter).connect(audio.destination)
  mine.sounds.add(voice)
  const beat = setInterval(() => {
    if (audio.currentTime < at) return
    meter.getFloatTimeDomainData(heights)
    loud(Math.min(1, Math.sqrt(heights.reduce((sum, value) => sum + value * value, 0) / heights.length) * 5))
  }, 50)
  voice.onended = () => {
    clearInterval(beat)
    mine.sounds.delete(voice)
  }
  voice.start(at)
  return at + sound.duration
}

/** A yes or a no was touched while NEXUS listened for one: the plan goes on, and so does its answer. */
function goOn() {
  if (!talk || !talk.open) return
  const { order, number } = talk.open
  talk.open = null
  hush(talk)
  closeMicrophone(talk)
  tell('working', '')
  void answerAloud(talk, order, number)
}

/** The words of the answer, as they are written. Of the lines before this order none is meant. */
function drawTalk() {
  if (!talk || !['working', 'speaking'].includes(talk.state)) return
  const last = (picture.said || []).at(-1)
  const answer = picture.writing || (last && last.by === 'nexus' && !talk.before.includes(last.id) ? last.text : '')
  if (answer) $('talk-words').textContent = answer
}
