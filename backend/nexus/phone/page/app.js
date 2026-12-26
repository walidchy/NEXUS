// The page a phone shows. It keeps one thing: a key that was made on this phone and cannot be copied out
// of it. Every message to the computer is signed with that key. Nothing here is built from text the
// computer sent: what it says is put on the page as plain words.
'use strict'

const $ = (id) => document.getElementById(id)
const text = new TextEncoder()
const WORDS = {
  voice: {
    off: 'The microphone is off',
    sleeping: 'Resting',
    listening: 'Listening',
    hearing: 'Hearing you',
    thinking: 'Thinking',
    speaking: 'Speaking',
    error: 'No microphone',
  },
  voiceMore: {
    off: 'NEXUS takes orders at the computer.',
    sleeping: 'It wakes when it hears its name.',
    listening: '',
    hearing: '',
    thinking: '',
    speaking: '',
    error: 'The microphone did not open.',
  },
  phase: {
    understanding: 'Reading an order',
    planning: 'Making a plan',
    awaiting_approval: 'Waiting for a yes at the computer',
    executing: 'Working',
    verifying: 'Checking the result',
  },
  refused: {
    wrong: 'That is not the code on the computer. Look again, and mind 0 and O, 1 and I.',
    closed: 'This code is no longer good. Ask for a new one on the computer: Settings, Phone, Add a phone.',
    used: 'This code was already used. Ask for a new one on the computer.',
    key: 'This browser made a key the computer cannot use.',
    slow: 'Too many tries. Wait a minute.',
    shape: 'The computer did not understand this phone. Update NEXUS on the computer.',
  },
}

// -- small tools --------------------------------------------------------------------------------

function base64(bytes) {
  let binary = ''
  for (const byte of new Uint8Array(bytes)) binary += String.fromCharCode(byte)
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function cleanCode(typed) {
  return typed.replace(/[\s-]+/g, '').toUpperCase().replace(/O/g, '0').replace(/[IL]/g, '1')
}

function show(view) {
  for (const id of ['start', 'pair', 'confirm', 'watch', 'trouble']) $(id).hidden = id !== view
  $('app').dataset.view = view
}

function link(state, words) {
  $('link').dataset.state = state
  $('link').textContent = words
}

function trouble(title, words, button, then) {
  $('trouble-title').textContent = title
  $('trouble-text').textContent = words
  $('trouble-go').textContent = button
  $('trouble-go').onclick = then
  show('trouble')
}

const pause = (ms) => new Promise((done) => setTimeout(done, ms))

// -- what this phone keeps ------------------------------------------------------------------------

function shelf() {
  return new Promise((done, fail) => {
    const opening = indexedDB.open('nexus', 1)
    opening.onupgradeneeded = () => opening.result.createObjectStore('kept')
    opening.onsuccess = () => done(opening.result)
    opening.onerror = () => fail(opening.error)
  })
}

async function kept(change) {
  const database = await shelf()
  try {
    return await new Promise((done, fail) => {
      const store = database.transaction('kept', change === undefined ? 'readonly' : 'readwrite').objectStore('kept')
      const asked = change === undefined ? store.get('me') : change === null ? store.delete('me') : store.put(change, 'me')
      asked.onsuccess = () => done(asked.result)
      asked.onerror = () => fail(asked.error)
    })
  } finally {
    database.close()
  }
}

// -- signed messages ------------------------------------------------------------------------------

let me = null
// How far the clock of this phone is from the clock of the computer, as the computer said.
let skew = 0

async function stamp(method, path, body) {
  const at = Date.now() + skew
  me.number = Math.max(at, me.number + 1)
  const digest = base64(await crypto.subtle.digest('SHA-256', text.encode(body)))
  const lines = ['NEXUS-PHONE-1', me.door, me.phone, method, path, at, me.number, digest].join('\n')
  const signature = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, me.key, text.encode(lines))
  return `NEXUS-PHONE ${me.phone}.${at}.${me.number}.${base64(signature)}`
}

/** One signed message. A clock that is off, or a number that is behind, is set right once and tried again. */
async function ask(method, path, body, signal) {
  for (let attempt = 0; ; attempt += 1) {
    const response = await fetch(path, {
      method,
      body: method === 'GET' ? undefined : body,
      headers: { Authorization: await stamp(method, path, body || '') },
      cache: 'no-store',
      signal,
    })
    if (response.status !== 409 || attempt > 1) return response
    const said = await response.json()
    if (said.error === 'clock') skew = said.now - Date.now()
    else if (said.error === 'number') me.number = said.after
    else return response
  }
}

// -- pairing --------------------------------------------------------------------------------------

function guessName() {
  const agent = navigator.userAgent
  if (/iPhone/.test(agent)) return 'iPhone'
  if (/iPad/.test(agent)) return 'iPad'
  if (/Android/.test(agent)) return /Mobile/.test(agent) ? 'Android phone' : 'Android tablet'
  return 'Phone'
}

function offerPairing(problem) {
  // The code came in the address, after #. It is taken out at once, so it stays in no history and no bookmark.
  const carried = cleanCode(decodeURIComponent(location.hash.slice(1)))
  if (location.hash) history.replaceState(null, '', location.pathname)
  if (carried) $('code').value = carried.slice(0, 4) + '-' + carried.slice(4, 8)
  if (!$('name').value) $('name').value = guessName()
  $('pair-problem').hidden = !problem
  $('pair-problem').textContent = problem || ''
  const apple = /iPhone|iPad/.test(navigator.userAgent)
  $('home-tip').hidden = !apple || navigator.standalone === true
  $('pair-go').disabled = false
  link('', '')
  show('pair')
}

async function pair(event) {
  event.preventDefault()
  const code = cleanCode($('code').value)
  const name = $('name').value.trim() || guessName()
  if (code.length !== 8) return offerPairing('The code has eight letters and digits.')
  $('pair-go').disabled = true
  try {
    // extractable: false. The private half can sign here, and can never be read, not even by this page.
    const pairOfKeys = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign'])
    const mine = new Uint8Array(await crypto.subtle.exportKey('raw', pairOfKeys.publicKey))
    const response = await fetch('/pair', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, name, key: base64(mine) }),
      cache: 'no-store',
    })
    const said = await response.json()
    if (!response.ok) return offerPairing(WORDS.refused[said.error] || 'The computer said no.')
    $('computer').textContent = said.computer

    // Both screens work the digits out on their own. They are the same only if the computer holds this key.
    const secret = await crypto.subtle.importKey('raw', text.encode(code), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
    const opening = text.encode(`NEXUS pairing\n${said.door}\n`)
    const message = new Uint8Array(opening.length + mine.length)
    message.set(opening)
    message.set(mine, opening.length)
    const mark = new DataView(await crypto.subtle.sign('HMAC', secret, message))
    const digits = String(mark.getUint32(0) % 1000000).padStart(6, '0')
    $('digits').textContent = digits.slice(0, 3) + ' ' + digits.slice(3)
    $('confirm-note').textContent = 'Waiting for the answer at the computer…'
    show('confirm')

    for (;;) {
      await pause(1000)
      const waited = await fetch('/pair/wait', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ waiting: said.waiting }),
        cache: 'no-store',
      })
      const answer = await waited.json()
      if (answer.state === 'waiting' || waited.status === 429) continue
      if (answer.state !== 'paired') {
        const why = answer.state === 'refused' ? 'The computer said no to this phone.' : WORDS.refused.closed
        return offerPairing(why)
      }
      me = { phone: answer.phone, door: said.door, computer: said.computer, name, key: pairOfKeys.privateKey, number: 0 }
      await kept(me)
      return watch()
    }
  } catch (error) {
    console.error(error)
    offerPairing('The computer did not answer. Is Phone Link still on, and is this phone on the same Wi-Fi?')
  }
}

// -- watching -------------------------------------------------------------------------------------

let watching = null
let following = false

function draw(picture) {
  $('computer').textContent = picture.computer
  const busy = WORDS.phase[picture.phase]
  $('core').dataset.voice = picture.voice
  $('core').dataset.phase = picture.phase
  $('doing').textContent = busy || WORDS.voice[picture.voice] || 'Resting'
  $('doing-more').textContent = busy ? '' : WORDS.voiceMore[picture.voice] || ''

  for (const name of ['cpu', 'memory', 'disk', 'battery']) {
    const value = picture.vitals[name]
    $(name).textContent = value === null ? '–' : `${value}%`
    $(`${name}-bar`).style.width = `${value === null ? 0 : Math.min(100, value)}%`
    const high = name === 'battery' ? value !== null && value <= 15 : value !== null && value >= 90
    $(`${name}-bar`).toggleAttribute('data-high', high)
  }
  $('battery-box').hidden = picture.vitals.battery === null
  if (picture.vitals.battery !== null && picture.vitals.charging) $('battery').textContent += ' ⚡'

  const plans = picture.plans.map((plan) => {
    const box = document.createElement('article')
    box.className = 'plan'
    const title = document.createElement('h2')
    title.textContent = plan.request
    const steps = document.createElement('ol')
    for (const step of plan.steps) {
      const line = document.createElement('li')
      line.dataset.state = step.state
      line.textContent = step.title
      steps.append(line)
    }
    box.append(title, steps)
    return box
  })
  $('plans').replaceChildren(...plans)

  const said = picture.said.map((line) => {
    const bubble = document.createElement('p')
    bubble.dataset.by = line.by
    bubble.textContent = line.text
    return bubble
  })
  $('said').replaceChildren(...said)
}

async function follow(signal) {
  const response = await ask('GET', '/stream', '', signal)
  if (response.status === 401) return 'unknown'
  if (!response.ok) throw new Error(`The computer answered ${response.status}`)
  link('live', 'Live')
  if (!response.body) {
    // A browser that cannot read an answer as it arrives asks again every few seconds instead.
    await response.text().catch(() => {})
    for (;;) {
      const once = await ask('GET', '/state', '', signal)
      if (once.status === 401) return 'unknown'
      if (once.ok) draw(await once.json())
      await pause(3000)
    }
  }
  const reader = response.body.getReader()
  const letters = new TextDecoder()
  let rest = ''
  let silence = setTimeout(() => watching && watching.abort(), 45000)
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) return 'ended'
      // Even an empty line says that the computer is still there.
      clearTimeout(silence)
      silence = setTimeout(() => watching && watching.abort(), 45000)
      rest += letters.decode(value, { stream: true })
      for (let cut = rest.indexOf('\n'); cut >= 0; cut = rest.indexOf('\n')) {
        const line = rest.slice(0, cut)
        rest = rest.slice(cut + 1)
        if (line) draw(JSON.parse(line))
      }
    }
  } finally {
    clearTimeout(silence)
  }
}

async function watch() {
  // One loop at a time, however often the phone is woken.
  if (following) return
  following = true
  $('computer').textContent = me.computer
  show('watch')
  try {
    for (let wait = 1000; me && !document.hidden; wait = Math.min(wait * 2, 8000)) {
      watching = new AbortController()
      try {
        link('', 'Connecting…')
        const ended = await follow(watching.signal)
        if (ended === 'unknown') {
          me = null
          await kept(null)
          link('', '')
          return trouble(
            'This phone is no longer paired',
            'It was removed at the computer, or the computer has a new certificate. Pair it again from Settings, Phone.',
            'Pair again',
            () => offerPairing(''),
          )
        }
        wait = 500
      } catch (error) {
        if (error.name !== 'AbortError') console.warn(error)
      }
      watching = null
      if (!me || document.hidden) return
      link('lost', 'Not reachable')
      $('doing-more').textContent = 'Is the computer on, on this Wi-Fi, with Phone Link turned on?'
      await pause(wait)
    }
  } finally {
    watching = null
    following = false
  }
}

function rest() {
  // In a pocket the phone does not stay connected, and the computer shows that nobody is watching.
  if (watching) watching.abort()
}

async function forget() {
  if (!confirm('Forget this computer on this phone? To see NEXUS again you pair again.')) return
  const leaving = me
  rest()
  try {
    // Tells the computer to take this phone off its list. If it is not reachable, the phone forgets anyway.
    const quick = new AbortController()
    setTimeout(() => quick.abort(), 4000)
    await ask('POST', '/bye', '{}', quick.signal)
  } catch (error) {
    console.warn(error)
  }
  if (me === leaving) me = null
  await kept(null)
  offerPairing('')
}

// -- start ----------------------------------------------------------------------------------------

async function start() {
  $('pair-form').addEventListener('submit', pair)
  $('forget').addEventListener('click', forget)
  document.addEventListener('visibilitychange', () => (document.hidden ? rest() : me && watch()))
  if (!window.isSecureContext || !window.crypto || !crypto.subtle || !window.indexedDB) {
    return trouble(
      'This browser cannot keep a key',
      'Open this page in Safari or Chrome, not in a private window, at the address that starts with https.',
      'Try again',
      () => location.reload(),
    )
  }
  try {
    me = (await kept()) || null
  } catch (error) {
    console.error(error)
    return trouble('This browser cannot keep a key', 'It did not let this page store anything. Private windows do that.', 'Try again', () => location.reload())
  }
  if (me && !location.hash) return watch()
  offerPairing('')
}

start()
