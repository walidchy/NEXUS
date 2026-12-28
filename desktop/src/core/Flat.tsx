import { useEffect, useRef } from 'react'
import { BANDS, levels } from '@/lib/levels'
import { around as sphere, HEART, join, type Point, weave } from './net'
import { CALM, GOLD, LOOKS, MOODS, POSES, type Rgb, seat } from './pose'
import type { SceneProps } from './Scene'

const WHITE: Rgb = [0.96, 0.95, 1]
const css = ([red, green, blue]: Rgb, alpha: number): string => `rgb(${red * 255} ${green * 255} ${blue * 255} / ${alpha})`

/** The same net, small enough to draw with a pen. */
const NET = weave(600)
const NERVES = NET.curves.reduce<{ seed: number; feeler: boolean; points: Point[] }[]>((all, { kind, from, to, t, seed }) => {
  if (kind === 'bridge') return all
  if (t[0] === 0) all.push({ seed, feeler: kind === 'feeler', points: [from] })
  all.at(-1)!.points.push(to)
  return all
}, [])
const SHELLS = [[60, 0.175, 0.14], [36, 0.285, 0.28]].map(([count = 0, radius = 0, far = 0]) => {
  const points = Array.from({ length: count }, (_, index) => sphere(index, count).map((value) => value * radius) as unknown as Point)
  return { points, lines: join(points, () => 4, far) }
})
/** Far, middle and near, each drawn in one stroke: what is behind the heart is dimmer. */
const DEPTHS = [0.1, 0.24, 0.5] as const
const depth = (z: number): number => (z < -0.35 ? 0 : z < 0.35 ? 1 : 2)
/** How long a word takes from one node to the next, in pictures. */
const PAST = 24
/** Milliseconds from one picture to the next: as it is seen, while somebody works in another window, and held still. */
const [SEEN, ASIDE, STILL] = [41, 82, 250]

/** The same core drawn with plain lines, for computers without a working 3D driver. */
export default function Flat(props: SceneProps) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const latest = useRef(props)
  useEffect(() => {
    latest.current = props
  })

  useEffect(() => {
    const board = canvas.current
    const pen = board?.getContext('2d')
    if (!board || !pen) return
    let frame = 0
    let last = 0
    let time = 0
    let run = 0
    const now = { ...POSES.idle }
    const past = new Array<number>(PAST).fill(0)
    let was = latest.current.phase
    let wave = 0
    /** `again` draws the picture as it stands, without letting time pass. */
    const draw = (stamp: number, again = false): void => {
      if (!again) frame = requestAnimationFrame(draw)
      const { phase, around, done, kept, still, marks } = latest.current
      const lively = phase === 'listening' || document.hasFocus()
      if (!again && stamp - last < (still ? STILL : lively ? SEEN : ASIDE)) return
      const step = again ? 0 : Math.min((stamp - last) / 1000, 0.1)
      if (!again) last = stamp
      if (!still) time += step
      if (phase !== was) {
        // Called from rest, or finished: one wave leaves the heart.
        if (!still && (phase === 'completed' || (phase === 'listening' && (was === 'idle' || was === 'completed' || was === 'failed')))) wave = 1
        was = phase
      }
      for (const key of ['stand', 'comb', 'flow', 'energy', 'scan'] as const) now[key] += (POSES[phase][key] - now[key]) * Math.min(1, step * 4)
      let sound = 0
      for (let band = 0; band < BANDS; band += 1) sound += Math.max(levels.heard[band] ?? 0, levels.said[band] ?? 0) / BANDS
      const inwards = phase === 'listening'
      if (step) {
        past.unshift(Math.min(1, sound * 2.4 + wave))
        past.pop()
        wave *= 0.7
        if (!still) run += step * (0.12 + now.flow * 0.4 + sound) * (inwards ? -1 : 1)
      }

      const { width, height } = board
      const size = Math.min(width, height) / (around.length ? 3.7 : 3.24)
      pen.setTransform(1, 0, 0, 1, width / 2, height / 2)
      pen.clearRect(-width / 2, -height / 2, width, height)
      const mood = MOODS[phase] ?? CALM
      const light = 0.55 + now.energy * 0.75
      const spin = time * (0.05 + now.flow * 0.05)
      const [cos, sin] = [Math.cos(spin), Math.sin(spin)]
      const swell = size * (1 + now.stand * 0.2 - now.comb * 0.08)
      /** Turned with the net, and seen from where the eye is. */
      const seen = ([x, y, z]: Point, by = swell): Point => {
        const deep = z * cos - x * sin
        const near = (6.2 / (6.2 - deep)) * by
        return [(x * cos + z * sin) * near, -y * near, deep]
      }

      const glow = pen.createRadialGradient(0, 0, 0, 0, 0, size * 1.6)
      glow.addColorStop(0, css(mood.hot, 0.14 + now.energy * 0.16 + sound * 0.3))
      glow.addColorStop(0.25, css(mood.cool, 0.08 + now.energy * 0.1))
      glow.addColorStop(1, css(mood.cool, 0))
      pen.fillStyle = glow
      pen.fillRect(-size * 1.6, -size * 1.6, size * 3.2, size * 3.2)

      // The threads: three strokes by depth, and one more for those a word passes through at this moment.
      const places = NET.nodes.map(({ at }) => seen(at))
      const lines = [new Path2D(), new Path2D(), new Path2D(), new Path2D()]
      for (const { from, to, leads } of NET.threads) {
        if (from === 0) continue
        const [a, b] = [places[from]!, places[to]!]
        const hop = NET.nodes[from]!.hops[0]
        const passing = leads && (past[Math.min(PAST - 1, Math.round((inwards ? 12 - hop : hop) * 1.2))] ?? 0) > 0.25
        const path = lines[passing ? 3 : depth(a[2])]!
        path.moveTo(a[0], a[1])
        path.lineTo(b[0], b[1])
      }
      pen.lineWidth = 1
      lines.forEach((path, index) => {
        pen.strokeStyle = index === 3 ? css(mood.hot, 0.55) : css(mood.cool, DEPTHS[index as 0 | 1 | 2] * light)
        pen.stroke(path)
      })

      // The nerves, and on each of them one spark.
      const nerves = new Path2D()
      const feelers = new Path2D()
      const sparks = new Path2D()
      for (const { seed, feeler, points } of NERVES) {
        const curve = points.map((point) => seen(point))
        const path = feeler ? feelers : nerves
        curve.forEach(([x, y], index) => (index ? path.lineTo(x, y) : path.moveTo(x, y)))
        if (feeler) continue
        const at = Math.floor((((run * (0.6 + seed) + seed * 7) % 1) + 1) % 1 * (curve.length - 4))
        curve.slice(at, at + 5).forEach(([x, y], index) => (index ? sparks.lineTo(x, y) : sparks.moveTo(x, y)))
      }
      pen.strokeStyle = css(mood.cool, 0.13 * light)
      pen.stroke(feelers)
      pen.strokeStyle = css(mood.hot, 0.24 * light)
      pen.stroke(nerves)
      pen.lineWidth = 1.6
      pen.strokeStyle = css(mood.hot, Math.min(1, 0.4 + now.comb * 0.4 + sound * 0.6))
      pen.stroke(sparks)

      NET.nodes.forEach(({ rank, memory, seed }, index) => {
        if (index === 0) return
        const [x, y, z] = places[index]!
        const gold = memory >= 0 && memory < kept
        const wide = gold ? 5 : rank > 1 ? 4.5 : rank > 0 ? 2.8 : 1.4
        const beat = 0.7 + 0.3 * Math.sin(time * (0.6 + seed * 1.6) + seed * 40)
        pen.fillStyle = css(gold && !MOODS[phase] ? GOLD : rank > 0 ? mood.hot : mood.cool, Math.min(1, (0.25 + (z + 1.4) * 0.28) * light * (gold ? 1.6 : 1) * beat))
        pen.beginPath()
        pen.arc(x, y, (wide / 2) * (6.2 / (6.2 - z)), 0, Math.PI * 2)
        pen.fill()
      })

      // The heart: two shells that turn against each other, and the light inside them.
      SHELLS.forEach(({ points, lines: pairs }, index) => {
        const by = (time * (0.22 + now.flow * 0.9) + 1) * (index ? 0.6 : -1)
        const [c, s] = [Math.cos(by), Math.sin(by)]
        const lift = size * (1 + sound * 0.5 + wave * 0.2)
        const turned = points.map(([x, y, z]) => [(x * c + z * s) * lift, -y * lift] as const)
        const shell = new Path2D()
        for (const [a, b] of pairs) {
          shell.moveTo(turned[a]![0], turned[a]![1])
          shell.lineTo(turned[b]![0], turned[b]![1])
        }
        pen.lineWidth = 1
        pen.strokeStyle = css(mood.hot, 0.28 + now.energy * 0.3)
        pen.stroke(shell)
      })
      const core = size * (0.1 + sound * 0.06 + wave * 0.03)
      const nucleus = pen.createRadialGradient(0, 0, 0, 0, 0, core * 1.6)
      nucleus.addColorStop(0, css(WHITE, 0.95))
      nucleus.addColorStop(0.45, css(mood.hot, 0.8))
      nucleus.addColorStop(1, css(mood.hot, 0))
      pen.fillStyle = nucleus
      pen.beginPath()
      pen.arc(0, 0, core * 1.6, 0, Math.PI * 2)
      pen.fill()

      if (sound > 0.02) {
        pen.lineWidth = 1.5
        pen.strokeStyle = css(mood.hot, Math.min(1, 0.3 + sound * 2))
        pen.beginPath()
        for (let point = 0; point <= 96; point += 1) {
          const side = Math.abs((point / 96) * 2 - 1)
          const band = Math.min(BANDS - 1, Math.floor(side * BANDS))
          const far = size * (0.415 + Math.max(levels.heard[band] ?? 0, levels.said[band] ?? 0) * 0.16)
          const turn = (point / 96) * Math.PI * 2 - Math.PI / 2
          pen.lineTo(Math.cos(turn) * far, Math.sin(turn) * far)
        }
        pen.stroke()
      }

      if (!around.length) return
      pen.lineWidth = 2
      for (const [share, alpha] of [[1, 0.14], [done, 0.9]] as const) {
        pen.strokeStyle = css(LOOKS.done.colour, alpha)
        pen.beginPath()
        pen.arc(0, 0, size * 0.365, -Math.PI / 2, -Math.PI / 2 + share * Math.PI * 2)
        pen.stroke()
      }
      const seats = around.map((satellite) => seat(satellite, around.length).map((value, axis) => value * size * (axis === 1 ? -1 : 1)))
      around.forEach((satellite, index) => {
        const [x = 0, y = 0] = seats[index]!
        const far = Math.hypot(x, y)
        // A step hangs on the heart, or on the step it waits for.
        const [fromX = 0, fromY = 0] = seats[satellite.needs.at(-1) ?? -1] ?? [(x / far) * size * HEART * 1.2, (y / far) * size * HEART * 1.2]
        const look = LOOKS[satellite.state]
        pen.lineWidth = 1.5
        pen.strokeStyle = css(look.colour, satellite.state === 'pending' ? 0.3 : 0.7)
        pen.beginPath()
        pen.moveTo(fromX, fromY)
        pen.quadraticCurveTo((fromX + x) / 2 - (y - fromY) * 0.14, (fromY + y) / 2 + (x - fromX) * 0.14, x, y)
        pen.stroke()
        pen.fillStyle = css(look.colour, 1)
        pen.beginPath()
        pen.arc(x, y, 4, 0, Math.PI * 2)
        pen.fill()
        place(marks.current.get(satellite.id), width / 2 + x, height / 2 + y)
      })
    }
    const resize = new ResizeObserver(() => {
      // A new size empties the picture. It is drawn again at once, before the screen is, so that the
      // core does not go blank while the window is dragged larger or smaller.
      board.width = board.clientWidth
      board.height = board.clientHeight
      draw(performance.now(), true)
    })
    resize.observe(board)
    frame = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(frame)
      resize.disconnect()
    }
  }, [])

  return <canvas ref={canvas} className="size-full" aria-hidden />
}

function place(mark: HTMLElement | undefined, x: number, y: number): void {
  if (!mark) return
  mark.style.transform = `translate(${x}px, ${y}px)`
  mark.style.opacity = '1'
}
