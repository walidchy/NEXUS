// The core, as on the computer: a heart, nerves that leave it, and the net they hold up. Here it is small enough to
// be drawn with a pen. It moves while somebody looks at it, and every change comes from the state of NEXUS.
'use strict'

const TONES = {
  calm: { hot: [186, 181, 255], cool: [89, 105, 242] },
  asks: { hot: [255, 196, 106], cool: [214, 104, 36] },
  wrong: { hot: [255, 138, 124], cool: [150, 44, 52] },
}
/** How fast it turns, how brightly it burns, how many thoughts run along its nerves, and how strongly it beats. */
const MOODS = {
  rest: { turn: 0.1, light: 0.6, run: 0.16, beat: 0.05 },
  listens: { turn: 0.16, light: 0.9, run: 0.3, beat: 0.16 },
  works: { turn: 0.42, light: 1, run: 0.9, beat: 0.08 },
  speaks: { turn: 0.18, light: 1, run: 0.4, beat: 0.3 },
}
const PICTURES = 1000 / 30

/** A repeatable chance, so that it is the same core each time. */
function chance(seed) {
  let state = seed
  return () => {
    state = (state + 0x6d2b79f5) | 0
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state)
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296
  }
}

/** Places spread evenly over a ball. */
function around(index, count) {
  const y = 1 - (2 * (index + 0.5)) / count
  const ring = Math.sqrt(1 - y * y)
  const turn = index * Math.PI * (3 - Math.sqrt(5))
  return [Math.cos(turn) * ring, y, Math.sin(turn) * ring]
}

/** Every place joined to its nearest neighbours, each pair once. */
function join(places, most, far) {
  const pairs = new Map()
  places.forEach((a, index) => {
    places
      .map((b, other) => [Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]), other])
      .filter(([distance, other]) => other !== index && distance < far)
      .sort((one, two) => one[0] - two[0])
      .slice(0, most(index))
      .forEach(([, other]) => pairs.set(`${Math.min(index, other)} ${Math.max(index, other)}`, [index, other]))
  })
  return [...pairs.values()]
}

function weave(count) {
  const next = chance(11)
  const bell = () => (next() + next() + next() - 1.5) / 0.9
  const near = ([x, y, z], by) => [x + bell() * by, y + bell() * by, z + bell() * by]
  const knots = Array.from({ length: Math.max(6, Math.round(count / 11)) }, (_, index, all) => {
    const far = 0.62 + 0.36 * next()
    return near(around(index, Math.max(6, Math.round(count / 11))), 0.14).map((value) => value * far)
  })
  const places = [...knots]
  while (places.length < count) {
    const at = next() < 0.45 ? near(knots[Math.floor(next() * knots.length)], 0.2) : around(Math.floor(next() * 997), 997).map((value) => value * 1)
    const far = next() < 0.45 ? 1 : 0.42 + 0.62 * next() ** 0.7
    const place = at.map((value) => value * far)
    const reach = Math.hypot(...place)
    if (reach > 0.36 && reach < 1.12) places.push(place)
  }
  const nerves = knots.map((knot) => {
    const side = around(Math.floor(next() * 500), 500)
    const seed = next()
    const points = Array.from({ length: 13 }, (_, step) => {
      const t = step / 12
      const lift = Math.sin(t * Math.PI) * 0.16
      return knot.map((value, axis) => value * (0.2 + 0.8 * t) + side[axis] * lift + side[(axis + 1) % 3] * lift * 0.5 * Math.sin(t * 6 + seed * 6))
    })
    return { points, seed }
  })
  const heart = Array.from({ length: 30 }, (_, index) => around(index, 30).map((value) => value * 0.2))
  return {
    places,
    knots: knots.length,
    seeds: places.map(() => next()),
    lines: join(places, (index) => (index < knots.length ? 6 : 3), 0.62 * Math.cbrt(110 / count)),
    nerves,
    heart,
    shell: join(heart, () => 4, 0.17),
  }
}

/** Draws the core on this canvas while it can be seen. What comes back changes its mood. */
function core(canvas) {
  const net = weave(Number(canvas.dataset.nodes))
  const pen = canvas.getContext('2d')
  const still = matchMedia('(prefers-reduced-motion: reduce)')
  const now = { ...MOODS.rest }
  let wanted = MOODS.rest
  let tone = TONES.calm
  let [time, run, last, wave] = [0, 0, 0, 0]
  // How loud it is right now, and how far the core has followed.
  let [voice, heard] = [0, 0]
  const paint = ([red, green, blue], alpha) => `rgb(${red} ${green} ${blue} / ${Math.max(0, Math.min(1, alpha))})`

  function draw(stamp) {
    requestAnimationFrame(draw)
    if (document.hidden || !canvas.clientWidth || stamp - last < (still.matches ? 400 : PICTURES - 2)) return
    const step = Math.min((stamp - last) / 1000, 0.1)
    last = stamp
    const pixels = Math.min(devicePixelRatio || 1, 2)
    const wide = Math.round(canvas.clientWidth * pixels)
    if (canvas.width !== wide) canvas.width = canvas.height = wide
    for (const key of Object.keys(now)) now[key] += (wanted[key] - now[key]) * Math.min(1, step * 4)
    heard += (voice - heard) * Math.min(1, step * 14)
    if (!still.matches) {
      time += step
      run += step * now.run
      wave = Math.max(0, wave - step * 0.9)
    }
    const beat = Math.sin(time * 5) * 0.5 + 0.5
    const small = net.places.length < 80
    const size = (wide / 2) * 0.86 * (1 + beat * now.beat * 0.12) * (1 - 0.1 * heard)
    const spin = time * 0.5 * now.turn * 2 + 0.6
    const [cos, sin, tilt] = [Math.cos(spin), Math.sin(spin), 0.24]
    const seen = ([x, y, z], by = size) => {
      const across = x * cos + z * sin
      const deep = z * cos - x * sin
      const up = y * Math.cos(tilt) - deep * Math.sin(tilt)
      const depth = y * Math.sin(tilt) + deep * Math.cos(tilt)
      const close = 5 / (5 - depth)
      return [across * close * by, -up * close * by, depth]
    }

    pen.setTransform(1, 0, 0, 1, wide / 2, wide / 2)
    pen.globalCompositeOperation = 'source-over'
    pen.clearRect(-wide / 2, -wide / 2, wide, wide)
    pen.globalCompositeOperation = 'lighter'
    const glow = pen.createRadialGradient(0, 0, 0, 0, 0, wide / 2)
    glow.addColorStop(0, paint(tone.hot, 0.2 + now.light * 0.16 + wave * 0.3 + heard * 0.35))
    glow.addColorStop(0.3, paint(tone.cool, 0.1 + now.light * 0.1))
    glow.addColorStop(1, paint(tone.cool, 0))
    pen.fillStyle = glow
    pen.fillRect(-wide / 2, -wide / 2, wide, wide)

    // The threads, in three strokes: what is behind the heart is dimmer.
    const spots = net.places.map((place) => seen(place))
    const depths = [new Path2D(), new Path2D(), new Path2D()]
    for (const [from, to] of net.lines) {
      const [a, b] = [spots[from], spots[to]]
      const deep = a[2] + b[2]
      const path = depths[deep < -0.5 ? 0 : deep < 0.5 ? 1 : 2]
      path.moveTo(a[0], a[1])
      path.lineTo(b[0], b[1])
    }
    pen.lineCap = 'round'
    pen.lineWidth = pixels * (small ? 0.5 : 0.75)
    depths.forEach((path, index) => {
      pen.strokeStyle = paint(tone.cool, [0.2, 0.42, 0.75][index] * now.light)
      pen.stroke(path)
    })

    // The nerves, and a spark on each of them.
    const [nerves, sparks] = [new Path2D(), new Path2D()]
    for (const { points, seed } of net.nerves) {
      const curve = points.map((point) => seen(point))
      curve.forEach(([x, y], index) => (index ? nerves.lineTo(x, y) : nerves.moveTo(x, y)))
      const at = ((run * (0.7 + seed) + seed * 5) % 1) * (curve.length - 3)
      const from = curve[Math.floor(at)]
      const to = curve[Math.floor(at) + 2]
      sparks.moveTo(from[0], from[1])
      sparks.lineTo(to[0], to[1])
    }
    pen.lineWidth = pixels * (small ? 0.6 : 1)
    pen.strokeStyle = paint(tone.hot, 0.3 * now.light)
    pen.stroke(nerves)
    pen.lineWidth = pixels * (small ? 0.9 : 1.7)
    pen.strokeStyle = paint(tone.hot, 0.55 + now.run * 0.45)
    pen.stroke(sparks)

    spots.forEach(([x, y, deep], index) => {
      const knot = index < net.knots
      const near = 0.5 + (deep + 1) * 0.28
      const breath = 0.72 + 0.28 * Math.sin(time * (0.7 + net.seeds[index] * 1.8) + net.seeds[index] * 40)
      const radius = pixels * (knot ? 1.9 : 0.95) * near * (small ? 0.62 : 1)
      if (knot && !small) {
        pen.fillStyle = paint(tone.cool, 0.24 * near * breath * now.light)
        pen.beginPath()
        pen.arc(x, y, radius * 3.4, 0, 7)
        pen.fill()
      }
      pen.fillStyle = paint(tone.hot, (knot ? 0.95 : 0.62) * near * breath * now.light)
      pen.beginPath()
      pen.arc(x, y, radius, 0, 7)
      pen.fill()
    })

    // The heart: a shell of wires that turns the other way, and the light inside it.
    const inner = size * (1 + beat * now.beat + wave * 0.35 + heard * 0.75)
    const wires = new Path2D()
    const shell = net.heart.map(([x, y, z]) => {
      const back = -spin * 1.7
      return seen([x * Math.cos(back) + z * Math.sin(back), y, z * Math.cos(back) - x * Math.sin(back)], inner)
    })
    for (const [from, to] of net.shell) {
      wires.moveTo(shell[from][0], shell[from][1])
      wires.lineTo(shell[to][0], shell[to][1])
    }
    if (!small) {
      pen.lineWidth = pixels * 0.7
      pen.strokeStyle = paint(tone.hot, 0.5 * now.light)
      pen.stroke(wires)
    }
    const light = inner * (small ? 0.42 : 0.26)
    const nucleus = pen.createRadialGradient(0, 0, 0, 0, 0, light)
    nucleus.addColorStop(0, `rgb(255 255 255 / ${0.75 + now.light * 0.25})`)
    nucleus.addColorStop(0.22, paint(tone.hot, 0.55 + now.light * 0.4))
    nucleus.addColorStop(1, paint(tone.hot, 0))
    pen.fillStyle = nucleus
    pen.beginPath()
    pen.arc(0, 0, light, 0, 7)
    pen.fill()
  }
  requestAnimationFrame(draw)

  const change = (mood, colour) => {
    // Something ended well, or began: one wave leaves the heart.
    if (MOODS[mood] !== wanted && (mood === 'works' || wanted === MOODS.works)) wave = 1
    wanted = MOODS[mood]
    tone = TONES[colour]
  }
  change.loud = (value) => {
    voice = value
  }
  return change
}
