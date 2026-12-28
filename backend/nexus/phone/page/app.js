// The page a phone shows. It keeps one thing: a key that was made on this phone and cannot be copied out
// of it. Every message to the computer is signed with that key. Nothing here is built from text the
// computer sent: what it says is put on the page as plain words.
//
// A phone that may only watch sees the state of the computer. One that may give orders has a line to write on: the
// order is read, judged and carried out by the computer, and what a phone may say yes to is decided there too.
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
  // For a phone that gives orders, the microphone of the computer is beside the point.
  orders: { ready: 'Ready', yours: 'Waiting for your yes', theirs: 'Needs you at the computer', listening: 'Listening at the computer', hearing: 'Listening at the computer', speaking: 'Speaking at the computer' },
  // What the buttons for the computer itself write. It is an order like any other, and it asks before it happens.
  power: { Lock: 'Lock the computer', Sleep: 'Put the computer to sleep', Restart: 'Restart the computer', 'Shut down': 'Shut down the computer' },
  lost: 'The computer does not answer. Is it on and awake, on this Wi-Fi, with Phone Link turned on?',
  down: 'The computer went down, as it was told. After a restart it is here again once you have signed in there.',
  notSent: {
    0: 'The computer did not answer.',
    401: 'This phone is no longer paired.',
    403: 'This phone may not send files. It can be allowed at the computer: Settings, Phone.',
    410: 'It took too long. Send it again.',
    413: 'This is too large: 200 MB is the most.',
    429: 'Too many at once. Wait a moment.',
    507: 'The disk of the computer is full.',
  },
  notTaken: {
    400: 'NEXUS could not read this.',
    401: 'This phone is no longer paired.',
    403: 'This phone may only watch now. It was changed at the computer.',
    413: 'This is too long to send.',
    429: 'That was a lot at once. Wait a moment.',
    500: 'Something went wrong on the computer. The details are in its log.',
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
  const digest = base64(await crypto.subtle.digest('SHA-256', typeof body === 'string' ? text.encode(body) : body))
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

// -- the picture ----------------------------------------------------------------------------------

/** What the computer said last: whole once, and since then only what changed in it. */
let picture = {}
/** What changes the mood of each picture of the core. */
let cores = []
/** What was written here and is not in the picture yet. */
let mine = []
/** Files on their way to the computer. They go one after the other. */
let sending = []
/** Files of the computer that this phone has fetched, by the name the computer gave each. */
const fetched = new Map()

function make(kind, className, words) {
  const node = document.createElement(kind)
  if (className) node.className = className
  if (words !== undefined) node.textContent = words
  return node
}

function button(className, words, then) {
  const node = make('button', className, words)
  node.type = 'button'
  node.addEventListener('click', then)
  return node
}

/** Put these things in this place, in this order. What is there already stays the same node: a finger may be on it. */
function place(parent, items, key, build, fill) {
  const there = new Map([...parent.children].map((node) => [node.dataset.key, node]))
  const nodes = items.map((item) => {
    const name = key(item)
    const node = there.get(name) || build()
    const shows = JSON.stringify(item)
    if (node.shows !== shows) {
      node.dataset.key = name
      node.shows = shows
      fill(node, item)
    }
    return node
  })
  const kept = new Set(nodes)
  for (const node of [...parent.children]) if (!kept.has(node)) node.remove()
  nodes.forEach((node, at) => {
    if (parent.children[at] !== node) parent.insertBefore(node, parent.children[at] || null)
  })
}

function take(news, whole) {
  if (news.page && news.page !== document.documentElement.dataset.page && sessionStorage.getItem('page') !== news.page) {
    // NEXUS was updated. The page that belongs to it is loaded, once, and a half written order is kept.
    sessionStorage.setItem('page', news.page)
    sessionStorage.setItem('draft', $('text').value)
    location.reload()
    return
  }
  picture = whole ? news : { ...picture, ...news }
  draw()
}

function draw() {
  const { orders, phase, voice, vitals, plans, said, may = [] } = picture
  const asks = plans.flatMap((plan) => (plan.asks || []).map((ask) => ({ ...ask, plan: plan.id })))
  $('app').toggleAttribute('data-orders', orders)
  $('order').hidden = $('more').hidden = !orders
  $('power').hidden = !may.includes('power')
  $('no-power').hidden = !$('power').hidden
  $('attach').hidden = !may.includes('files')
  $('app').toggleAttribute('data-hears', Boolean(orders && picture.hears && canTalk()))
  $('how').textContent = $('app').hasAttribute('data-hears') ? 'Write or speak' : 'Write'
  if (talk && !$('app').hasAttribute('data-hears')) leave()
  offer()
  $('where').textContent = picture.computer

  const colour = phase === 'awaiting_approval' ? 'asks' : !orders && (voice === 'error' || phase === 'failed') ? 'wrong' : 'calm'
  const mood = WORDS.phase[phase] || voice === 'thinking' ? 'works' : voice === 'speaking' ? 'speaks' : voice === 'listening' || voice === 'hearing' ? 'listens' : 'rest'
  for (const change of cores) change(mood, colour)
  const busy = orders && phase === 'awaiting_approval' ? WORDS.orders[asks.some((ask) => ask.here) ? 'yours' : 'theirs'] : WORDS.phase[phase]
  const words = busy || (orders ? WORDS.orders[voice] || WORDS.orders.ready : WORDS.voice[voice] || 'Resting')
  $('doing').textContent = words
  $('doing-more').textContent = busy ? '' : WORDS.voiceMore[voice] || ''
  // Where there is a conversation, the state stands under the name, as in any list of people one writes to.
  $('computer').textContent = orders ? words : picture.computer

  for (const name of ['cpu', 'memory', 'disk', 'battery']) {
    const value = vitals[name]
    $(name).textContent = value === null ? '–' : `${value}%`
    $(`${name}-bar`).style.width = `${value === null ? 0 : Math.min(100, value)}%`
    const high = name === 'battery' ? value !== null && value <= 15 : value !== null && value >= 90
    $(`${name}-bar`).toggleAttribute('data-high', high)
  }
  $('battery-box').hidden = vitals.battery === null
  if (vitals.battery !== null && vitals.charging) $('battery').textContent += ' ⚡'

  // What was written here is shown at once, until the computer shows it as a line of the conversation.
  for (const line of said) {
    const at = line.by === 'user' ? mine.findIndex((order) => order.state !== 'lost' && !order.before.includes(line.id)) : -1
    if (at < 0) continue
    mine.splice(at, 1)
    for (const order of mine) order.before.push(line.id)
  }
  drawThread()
  // A plan of one step that asks says the same twice: the question is enough.
  const shown = plans.filter((plan) => !orders || plan.steps.length > 1 || !plan.asks.length)
  place($('plans'), shown, (plan) => plan.id || plan.request, buildPlan, fillPlan)
  place($('asks'), orders ? asks : [], (ask) => `${ask.plan} ${ask.step} ${ask.seal}`, buildAsk, fillAsk)
  place($('ready'), picture.ready || [], (file) => file.id, buildReady, fillReady)
  drawEnd()
  drawTalk()
  settle()
}

/** Seconds until the computer goes down, by its own clock. Nothing when it was not told to. */
const left = () => (picture.ends ? Math.round((Date.parse(picture.ends) - Date.now() - skew) / 1000) : NaN)

/** It was told to shut down or restart. Until then one touch keeps it on. */
function drawEnd() {
  const seconds = left()
  $('ends').hidden = !(seconds >= 0)
  if (!(seconds >= 0)) return
  const at = new Date(Date.now() + seconds * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  $('ends-when').textContent = seconds < 100 ? `The computer goes down in ${seconds} s` : `The computer goes down at ${at}`
}

// -- the conversation -------------------------------------------------------------------------------

/** Whether the end of the conversation is in sight. Whoever scrolled up to read is left there. */
let atEnd = true

function drawThread() {
  const lines = (picture.said || []).map((line, at) => ({ ...line, key: line.id || String(at) }))
  if (picture.orders && picture.writing) lines.push({ by: 'nexus', text: picture.writing, key: 'writing' })
  if (picture.orders) for (const { name, text, state, problem } of mine) lines.push({ by: 'user', text, state, problem, key: name })
  if (picture.orders) for (const { key, name, state, part, problem } of sending) lines.push({ by: 'user', text: name, state, part, problem, key })
  place($('said'), lines, (line) => line.key, buildLine, fillLine)
  $('empty').hidden = !picture.orders || lines.length > 0
}

function buildLine() {
  const node = make('div', 'line')
  node.append(make('p'), make('div', 'chips'))
  return node
}

function fillLine(node, line) {
  const [words, chips] = node.children
  node.dataset.by = line.by
  node.dataset.state = line.state || ''
  words.textContent = line.text
  const buttons = (line.choices || []).map((choice) => button('chip', choice.label, () => give(choice.say)))
  if (line.state === 'sending') chips.replaceChildren(make('span', 'quiet', line.part === undefined ? 'Sending…' : `Sending… ${line.part}%`))
  else if (line.state === 'waits') chips.replaceChildren(make('span', 'quiet', 'Waits for its turn'))
  else if (line.state === 'stuck') {
    const file = sending.find((other) => other.key === line.key)
    const drop = () => {
      sending = sending.filter((other) => other !== file)
      drawThread()
    }
    chips.replaceChildren(make('span', 'problem', line.problem), button('chip', 'Send again', () => carry(file)), button('chip', 'Delete', drop))
  } else if (line.state === 'lost') {
    const order = mine.find((other) => other.name === line.key)
    const drop = () => {
      mine = mine.filter((other) => other !== order)
      drawThread()
    }
    chips.replaceChildren(make('span', 'problem', line.problem), button('chip', 'Send again', () => deliver(order)), button('chip', 'Delete', drop))
  } else chips.replaceChildren(...buttons)
}

/** Stay at the end while something is added there. A long answer stops at its first line, where reading begins. */
function settle() {
  const thread = $('thread')
  if (!atEnd || !picture.orders) return
  const last = $('said').lastElementChild
  const reads = last && last.dataset.by === 'nexus' && !$('plans').children.length ? last.offsetTop - 12 : Infinity
  thread.scrollTop = Math.min(reads, thread.scrollHeight - thread.clientHeight)
}

// -- giving an order --------------------------------------------------------------------------------

function give(words) {
  const text = words.trim()
  if (!text) return
  const before = (picture.said || []).map((line) => line.id)
  const order = { name: base64(crypto.getRandomValues(new Uint8Array(18))), text, state: 'sending', problem: '', before }
  mine.push(order)
  atEnd = true
  void deliver(order)
}

/** An answer that does not come is asked for again. The computer knows the order by its name, and does it once. */
async function deliver(order) {
  Object.assign(order, { state: 'sending', problem: 'Not sent. The computer did not answer.' })
  drawThread()
  settle()
  for (let attempt = 0; attempt < 3; attempt += 1) {
    if (attempt) await pause(attempt * 1500)
    const quick = new AbortController()
    const clock = setTimeout(() => quick.abort(), 15000)
    try {
      const answer = await ask('POST', '/order', JSON.stringify({ order: order.name, text: order.text }), quick.signal)
      if (answer.ok) {
        order.state = 'taken'
        // It went into a conversation that this phone does not show, such as a yes to a question of the desk.
        setTimeout(() => {
          mine = mine.filter((other) => other !== order)
          drawThread()
        }, 5000)
        return drawThread()
      }
      order.problem = WORDS.notTaken[answer.status] || `The computer answered ${answer.status}.`
      if (answer.status !== 429) break
    } catch (error) {
      console.warn(error)
    } finally {
      clearTimeout(clock)
    }
  }
  order.state = 'lost'
  drawThread()
  settle()
}

function write(event) {
  event.preventDefault()
  give($('text').value)
  $('text').value = ''
  grow()
  $('text').focus()
}

/** The line to write on is as high as what is written, up to a few lines. */
function grow() {
  const field = $('text')
  field.style.height = 'auto'
  field.style.height = `${field.scrollHeight + 2}px`
  offer()
}

/** One button at the end of the line: it sends what was written, and where nothing is, it listens. */
function offer() {
  const empty = !$('text').value.trim()
  $('send').disabled = empty
  $('mic').hidden = !talk && !(empty && $('app').hasAttribute('data-hears'))
  $('send').hidden = !$('mic').hidden
}

// -- files ------------------------------------------------------------------------------------------

const PIECE = 4 * 1024 * 1024
/** Up to this size a file for the phone is fetched before anybody touches it. */
const AT_ONCE = 25 * 1024 * 1024
const KINDS = { pdf: 'application/pdf', jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', gif: 'image/gif', webp: 'image/webp', heic: 'image/heic', mp4: 'video/mp4', mov: 'video/quicktime', mp3: 'audio/mpeg', wav: 'audio/wav', txt: 'text/plain', csv: 'text/csv', md: 'text/plain', zip: 'application/zip', docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation' }

const size = (bytes) => (bytes < 1024 ? `${bytes} bytes` : bytes < 1024 ** 2 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1024 ** 2).toFixed(1)} MB`)

function pick(event) {
  for (const file of event.target.files) sending.push({ key: base64(crypto.getRandomValues(new Uint8Array(18))), name: file.name || 'file', file, state: 'waits', part: 0, problem: '' })
  // The same file can be chosen a second time only when the field is empty again.
  event.target.value = ''
  atEnd = true
  drawThread()
  settle()
  void next()
}

/** The next file that waits, as long as none is on its way. */
async function next() {
  if (sending.some((one) => one.state === 'sending')) return
  const waits = sending.find((one) => one.state === 'waits')
  if (waits) await carry(waits)
}

/** One file, piece by piece. When the way breaks, the computer says with which piece to go on. */
async function carry(one) {
  Object.assign(one, { state: 'sending', problem: '' })
  drawThread()
  let answer = 0
  for (let attempt = 0; attempt < 4 && one.state === 'sending'; attempt += 1) {
    if (attempt) await pause(attempt * 1500)
    try {
      const begun = await ask('POST', '/file', JSON.stringify({ file: one.key, name: one.name, size: one.file.size }))
      answer = begun.status
      if (answer === 429) continue
      let said = begun.ok ? await begun.json() : null
      while (said && !said.name) {
        const bytes = await one.file.slice(said.next * PIECE, (said.next + 1) * PIECE).arrayBuffer()
        const taken = await ask('POST', `/file/${one.key}/${said.next}`, bytes)
        answer = taken.status
        said = taken.ok ? await taken.json() : null
        if (!said) break
        attempt = 0
        one.part = one.file.size ? Math.min(100, Math.round((said.next * PIECE * 100) / one.file.size)) : 100
        drawThread()
      }
      if (said) one.state = 'taken'
      // Too much at once is tried again, and so is a file that the computer has forgotten in the meantime.
      if (![200, 410, 429].includes(answer)) break
    } catch (error) {
      answer = 0
      console.warn(error)
    }
  }
  if (one.state === 'taken') {
    // The computer says in a moment that it is there, in a line of its own.
    setTimeout(() => {
      sending = sending.filter((other) => other !== one)
      drawThread()
    }, 2500)
  } else Object.assign(one, { state: 'stuck', problem: `Not sent. ${WORDS.notSent[answer] || `The computer answered ${answer}.`}` })
  drawThread()
  void next()
}

/** A file that a plan has laid ready for this phone. */
function buildReady() {
  const node = make('article', 'ask file')
  const two = make('div', 'two')
  const drop = button('no', 'Not now', () => done(node))
  const save = button('yes', 'Save', () => void keep(node))
  two.append(drop, save)
  const problem = make('p', 'problem')
  problem.hidden = true
  node.append(make('h2'), make('p', 'why'), problem, two)
  return node
}

function fillReady(node, file) {
  node.file = file
  node.children[0].textContent = file.name
  showReady(node)
  if (file.size <= AT_ONCE && !fetched.has(file.id)) void fetchReady(node)
}

function showReady(node, problem = '') {
  const { id, size: bytes } = node.file
  const here = fetched.get(id)
  node.children[1].textContent = `A file for this phone, ${size(bytes)}`
  node.children[2].textContent = problem
  node.children[2].hidden = !problem
  const save = node.querySelector('.yes')
  save.disabled = here !== undefined && !(here instanceof Blob)
  save.textContent = here instanceof Blob ? 'Save' : here === undefined ? 'Fetch' : `Fetching… ${here}%`
}

async function fetchReady(node) {
  const { id, name, size: bytes } = node.file
  const parts = []
  fetched.set(id, 0)
  showReady(node)
  try {
    for (let number = 0; number * PIECE < bytes || number === 0; number += 1) {
      const piece = await ask('GET', `/ready/${id}/${number}`, '')
      if (!piece.ok) throw new Error(`The computer answered ${piece.status}`)
      parts.push(await piece.arrayBuffer())
      fetched.set(id, Math.min(100, Math.round(((number + 1) * PIECE * 100) / Math.max(1, bytes))))
      showReady(node)
    }
    fetched.set(id, new Blob(parts, { type: KINDS[name.split('.').pop().toLowerCase()] || 'application/octet-stream' }))
    showReady(node)
  } catch (error) {
    console.warn(error)
    fetched.delete(id)
    showReady(node, 'It could not be fetched. The file may have changed.')
  }
}

/** Saving needs a touch of its own: a phone opens its sheet for a file only right after one. */
async function keep(node) {
  const { id, name } = node.file
  const blob = fetched.get(id)
  if (!(blob instanceof Blob)) return fetchReady(node)
  const file = new File([blob], name, { type: blob.type })
  if (navigator.canShare && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file] })
    } catch (error) {
      // The sheet was closed without choosing anything: the file stays ready.
      if (error.name === 'AbortError') return
      console.warn(error)
      return showReady(node, 'This phone did not take it.')
    }
  } else {
    const way = make('a')
    way.href = URL.createObjectURL(blob)
    way.download = name
    way.click()
    setTimeout(() => URL.revokeObjectURL(way.href), 60000)
  }
  await done(node)
}

async function done(node) {
  fetched.delete(node.file.id)
  node.remove()
  await send('/taken', { file: node.file.id })
}

// -- a plan that runs, and its questions ------------------------------------------------------------

function buildPlan() {
  const node = make('article', 'plan')
  const head = make('header')
  const stop = button('stop', 'Stop', async () => {
    stop.disabled = true
    stop.textContent = 'Stopping…'
    if ((await send('/stop', { plan: node.plan })) === 200) return
    stop.disabled = false
    stop.textContent = 'Stop'
  })
  head.append(make('h2'), stop)
  node.append(head, make('ol'))
  return node
}

function fillPlan(node, plan) {
  node.plan = plan.id
  const [head, steps] = node.children
  head.children[0].textContent = plan.request
  head.children[1].hidden = !plan.id
  steps.hidden = !plan.steps.length
  place(steps, plan.steps.map((step, at) => ({ ...step, at })), (step) => String(step.at), () => make('li'), (line, step) => {
    line.dataset.state = step.state
    line.textContent = step.title
  })
}

/** Milliseconds in which a question that has just come takes no answer: the finger was meant for the one before. */
const SETTLING = 600

function buildAsk() {
  const node = make('article', 'ask')
  const say = (yes) => async () => {
    if (performance.now() - node.since < SETTLING || node.dataset.said) return
    node.dataset.said = yes ? 'yes' : 'no'
    const { plan, step, seal } = node.ask
    const answer = await send('/answer', { plan, step, seal, yes })
    if (answer === 200 || answer === 410) return goOn()
    // It did not arrive, or it is not for a phone to say. The question stays, with the reason.
    delete node.dataset.said
    if (answer === 403) node.dataset.here = 'false'
    else node.querySelector('.problem').hidden = false
  }
  const two = make('div', 'two')
  two.append(button('no', 'No', say(false)), button('yes', 'Yes, do it', say(true)))
  const problem = make('p', 'problem', 'Not sent. Try again.')
  problem.hidden = true
  node.append(make('h2'), make('p', 'touches'), make('p', 'why'), make('p', 'why'), make('p', 'desk', 'This one needs a yes at the computer.'), problem, two)
  return node
}

function fillAsk(node, ask) {
  node.ask = ask
  node.since = performance.now()
  node.dataset.here = String(ask.here)
  const [title, touches, why, covers] = node.children
  title.textContent = ask.title
  touches.textContent = ask.touches
  touches.hidden = !ask.touches || ask.touches === ask.title
  // A path or a command is shown in the letters of a machine, a warning in words like the rest.
  touches.toggleAttribute('data-words', /^[A-Z][^/\\]*[,.] /.test(ask.touches))
  why.textContent = ask.why
  covers.textContent = `A yes is for the other files in ${ask.covers}, too, until this task is done.`
  covers.hidden = !ask.covers || !ask.here
  node.querySelector('.no').textContent = ask.here ? 'No' : 'No, leave it'
}

/** One small message. Returns how the computer answered, or 0 when it did not. */
async function send(path, body) {
  const quick = new AbortController()
  const clock = setTimeout(() => quick.abort(), 10000)
  try {
    return (await ask('POST', path, JSON.stringify(body), quick.signal)).status
  } catch (error) {
    console.warn(error)
    return 0
  } finally {
    clearTimeout(clock)
  }
}

// -- watching -------------------------------------------------------------------------------------

let watching = null
let following = false

async function follow(signal) {
  const response = await ask('GET', '/stream', '', signal)
  if (response.status === 401) return 'unknown'
  if (!response.ok) throw new Error(`The computer answered ${response.status}`)
  link('live', 'Live')
  $('lost').hidden = true
  if (!response.body) {
    // A browser that cannot read an answer as it arrives asks again every few seconds instead.
    await response.text().catch(() => {})
    for (;;) {
      const once = await ask('GET', '/state', '', signal)
      if (once.status === 401) return 'unknown'
      if (once.ok) take(await once.json(), true)
      await pause(3000)
    }
  }
  const reader = response.body.getReader()
  const letters = new TextDecoder()
  let rest = ''
  let first = true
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
        if (line) take(JSON.parse(line), first)
        if (line) first = false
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
  fit()
  try {
    for (let wait = 1000; me && !document.hidden; wait = Math.min(wait * 2, 8000)) {
      watching = new AbortController()
      try {
        link('', 'Connecting…')
        const ended = await follow(watching.signal)
        if (ended === 'unknown') {
          me = null
          await kept(null)
          alone()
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
      $('lost').textContent = left() < 5 ? WORDS.down : WORDS.lost
      $('lost').hidden = false
      await pause(wait)
    }
  } finally {
    watching = null
    following = false
  }
}

function rest() {
  leave()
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
  alone()
  offerPairing('')
}

/** Nothing of the computer stays on the page of a phone that is not paired with it. */
function alone() {
  leave()
  picture = {}
  mine = []
  sending = []
  fetched.clear()
  for (const id of ['said', 'plans', 'asks', 'ready']) $(id).replaceChildren()
  $('app').removeAttribute('data-orders')
  $('computer').textContent = ''
  $('more').hidden = $('drawer').hidden = true
  $('text').value = ''
  link('', '')
}

// -- the size of the screen -------------------------------------------------------------------------

/** The page is as high as what is free above the keyboard. An iPhone says that only through the visual viewport. */
function fit() {
  const view = window.visualViewport
  const free = view ? view.height : innerHeight
  document.documentElement.style.setProperty('--free', `${Math.round(free)}px`)
  document.documentElement.style.setProperty('--up', `${Math.round(view ? view.offsetTop : 0)}px`)
  $('app').toggleAttribute('data-keyboard', innerHeight - free > 120)
  settle()
}

function furnish() {
  cores = [...document.querySelectorAll('.core')].map((canvas) => core(canvas))
  $('order').addEventListener('submit', write)
  $('text').addEventListener('input', grow)
  $('text').addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) write(event)
  })
  $('thread').addEventListener('scroll', () => {
    const { scrollHeight, scrollTop, clientHeight } = $('thread')
    const last = $('said').lastElementChild
    // At the end, or at the first line of a long answer, where the page itself stopped.
    atEnd = scrollHeight - scrollTop - clientHeight < 60 || (last !== null && Math.abs(last.offsetTop - 12 - scrollTop) < 4)
  }, { passive: true })
  $('more').addEventListener('click', () => {
    $('drawer').hidden = !$('drawer').hidden
    $('more').setAttribute('aria-expanded', String(!$('drawer').hidden))
    settle()
  })
  for (const one of document.querySelectorAll('[data-forget]')) one.addEventListener('click', forget)
  const power = Object.entries(WORDS.power).map(([name, order]) => button('plain', name, () => {
    $('more').click()
    give(order)
  }))
  $('power').replaceChildren(...power)
  $('ends-no').addEventListener('click', () => give('Cancel the shut down'))
  $('attach').addEventListener('click', () => $('files').click())
  $('mic').addEventListener('click', touch)
  $('leave').addEventListener('click', leave)
  $('files').addEventListener('change', pick)
  setInterval(() => picture.ends && drawEnd(), 1000)
  const view = window.visualViewport
  for (const event of ['resize', 'scroll']) (view || window).addEventListener(event, fit)
  $('text').value = sessionStorage.getItem('draft') || ''
  sessionStorage.removeItem('draft')
  grow()
}

// -- start ----------------------------------------------------------------------------------------

async function start() {
  $('pair-form').addEventListener('submit', pair)
  furnish()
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
