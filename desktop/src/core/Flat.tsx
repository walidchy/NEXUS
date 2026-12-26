import { useEffect, useRef } from 'react'
import { BANDS, levels } from '@/lib/levels'
import { CALM, EMBER, LOOKS, MOODS, onOrbit, POSES, type Rgb } from './pose'
import type { SceneProps } from './Scene'
import { along, type Point, weave } from './web'

const COUNT = 700
const GOLDEN = Math.PI * (3 - Math.sqrt(5))
const WHITE: Rgb = [1, 0.96, 0.87]
const css = ([red, green, blue]: Rgb, alpha: number): string => `rgb(${red * 255} ${green * 255} ${blue * 255} / ${alpha})`

/** The web, small enough to draw with a pen: every thread as a few points, and the large nodes. */
const WEB = weave(64)
const THREADS = WEB.threads.map((thread) => {
  const pieces = Math.max(1, Math.round(thread.pieces / 2))
  return { warm: thread.warm > 0.75, points: Array.from({ length: pieces + 1 }, (_, index) => along(thread, index / pieces)) }
})
const HUBS = WEB.nodes.filter((node) => node.large).map((node) => node.at)
/** Far, middle and near, each drawn in one stroke: what is behind the sun is dimmer. */
const DEPTHS = [0.13, 0.27, 0.5] as const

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
    const now = { ...POSES.idle }
    let was = latest.current.phase
    let woke = 0
    /** `again` draws the picture as it stands, without letting time pass. */
    const draw = (stamp: number, again = false): void => {
      if (!again) frame = requestAnimationFrame(draw)
      const { phase, around, done, still, marks } = latest.current
      if (!again && stamp - last < (still ? 250 : 41)) return
      const step = again ? 0 : Math.min((stamp - last) / 1000, 0.1)
      if (!again) last = stamp
      if (!still) time += step
      if (phase !== was) {
        // Called from rest: one ring leaves the core, so the eye sees that it woke.
        if (phase === 'listening' && (was === 'idle' || was === 'completed' || was === 'failed') && !still) woke = 0.001
        was = phase
      }
      for (const key of ['stand', 'comb', 'flow', 'energy', 'scan'] as const) now[key] += (POSES[phase][key] - now[key]) * Math.min(1, step * 4)
      const { width, height } = board
      const size = Math.min(width, height) * 0.23
      pen.setTransform(1, 0, 0, 1, width / 2, height / 2)
      pen.clearRect(-width / 2, -height / 2, width, height)
      const poles = around.map((satellite) => ({ satellite, at: onOrbit(satellite, time), look: LOOKS[satellite.state] }))
      const mood = MOODS[phase] ?? CALM
      // Gold near the sun while all is well. A mood of its own colours it as it colours the rest.
      const ember = MOODS[phase]?.hot ?? EMBER
      let sound = 0
      for (let band = 0; band < BANDS; band += 1) sound += Math.max(levels.heard[band] ?? 0, levels.said[band] ?? 0) / BANDS

      // The light around the sun.
      const glow = pen.createRadialGradient(0, 0, 0, 0, 0, size * 1.7)
      glow.addColorStop(0, css(ember, 0.16 + now.energy * 0.16 + sound * 0.35))
      glow.addColorStop(0.35, css(mood.hot, 0.05 + now.energy * 0.05))
      glow.addColorStop(1, css(mood.hot, 0))
      pen.fillStyle = glow
      pen.fillRect(-size * 1.7, -size * 1.7, size * 3.4, size * 3.4)

      // The web: threads over three shells, turning slowly. What is behind the sun is dimmer.
      const spin = time * (0.05 + now.flow * 0.09) * 0.6
      const cos = Math.cos(spin)
      const sin = Math.sin(spin)
      const turned = ([x, y, z]: Point): Point => [x * cos + z * sin, y, z * cos - x * sin]
      const swell = 1 + now.stand * 0.3 + sound * 0.5
      const lifted = (point: Point): number => size * (Math.hypot(...point) > 0.75 ? swell : 1)
      pen.lineWidth = 1
      for (const warm of [false, true]) {
        DEPTHS.forEach((light, depth) => {
          pen.strokeStyle = css(warm ? ember : mood.cool, light * (0.7 + now.energy * 0.7) * (warm ? 1.5 : 1))
          pen.beginPath()
          for (const thread of THREADS) {
            if (thread.warm !== warm) continue
            const points = thread.points.map(turned)
            const middle = points[Math.floor(points.length / 2)]!
            if (Math.min(2, Math.max(0, Math.floor((middle[2] + 1.2) / 0.8))) !== depth) continue
            points.forEach((point, index) => {
              const by = lifted(thread.points[index]!)
              if (index === 0) pen.moveTo(point[0] * by, -point[1] * by)
              else pen.lineTo(point[0] * by, -point[1] * by)
            })
          }
          pen.stroke()
        })
      }

      // The sun: white where it burns, the colour of the ember where it cools.
      const sun = pen.createRadialGradient(-size * 0.07, -size * 0.07, 0, 0, 0, size * 0.3)
      sun.addColorStop(0, css(WHITE, 0.7 + now.energy * 0.3))
      sun.addColorStop(0.4, css(WHITE, 0.45 + now.energy * 0.35))
      sun.addColorStop(0.75, css(ember, 0.95))
      sun.addColorStop(1, css(ember, 0.5))
      pen.fillStyle = sun
      pen.beginPath()
      pen.arc(0, 0, size * (0.3 + sound * 0.06), 0, Math.PI * 2)
      pen.fill()

      // Its rays: sound as it is heard or spoken, the same on both sides.
      pen.lineWidth = Math.max(1, size * 0.012)
      for (let bar = 0; bar < 96; bar += 1) {
        const half = Math.abs((bar / 96) * 2 - 1)
        const band = Math.min(BANDS - 1, Math.floor(half * BANDS))
        const level = Math.max(levels.heard[band] ?? 0, levels.said[band] ?? 0)
        const turn = (bar / 96) * Math.PI * 2 + Math.PI / 2
        pen.strokeStyle = css(level > 0.5 ? mood.hot : ember, 0.14 + level * 0.86)
        pen.beginPath()
        pen.moveTo(Math.cos(turn) * size * 0.35, Math.sin(turn) * size * 0.35)
        pen.lineTo(Math.cos(turn) * size * (0.365 + level * 0.42), Math.sin(turn) * size * (0.365 + level * 0.42))
        pen.stroke()
      }

      // The large nodes around the sun, where many threads meet.
      for (const hub of HUBS) {
        const [x, y, z] = turned(hub)
        const halo = pen.createRadialGradient(x * size, -y * size, 0, x * size, -y * size, size * 0.09)
        halo.addColorStop(0, css(WHITE, 0.3 + (z + 1) * 0.35))
        halo.addColorStop(0.25, css(ember, 0.25 + (z + 1) * 0.2))
        halo.addColorStop(1, css(ember, 0))
        pen.fillStyle = halo
        pen.fillRect(x * size - size * 0.09, -y * size - size * 0.09, size * 0.18, size * 0.18)
      }

      for (let index = 0; index < COUNT; index += 1) {
        const y = 1 - (2 * (index + 0.5)) / COUNT
        const ring = Math.sqrt(1 - y * y)
        const turn = index * GOLDEN + time * (0.08 + now.flow * 0.14) * (index % 3 === 1 ? -1 : 1)
        const x = Math.cos(turn) * ring
        const z = Math.sin(turn) * ring
        const band = Math.min(BANDS - 1, Math.floor(Math.abs(y) * BANDS))
        const heard = levels.heard[band] ?? 0
        // While NEXUS thinks, the sparks fall into lanes.
        const lane = (Math.round((y * 0.5 + 0.5) * 11) / 11) * 2 - 1
        const height = y + (lane - y) * now.comb
        let reach = 1 + now.stand * 0.3 + heard * 0.34
        let colour: Rgb = z > 0 ? mood.hot : mood.cool
        let light = (0.14 + now.energy * 0.4) * (0.35 + (z + 1) * 0.33) + heard * 0.5
        for (const { at, look } of poles) {
          const near = Math.max(0, (x * at[0] + y * at[1] + z * at[2]) / Math.hypot(...at)) ** 7 * look.pull
          if (near < 0.05) continue
          reach += near * 0.32
          colour = look.colour
          light += near * 0.6
        }
        const dot = 1.2 + (z + 1) * 0.8
        pen.fillStyle = css(colour, Math.min(1, light))
        pen.fillRect(x * size * reach - dot / 2, -height * size * reach - dot / 2, dot, dot)
      }
      if (woke > 0) {
        woke = Math.min(1, woke + step * 1.3)
        pen.lineWidth = 1 + (1 - woke) * size * 0.03
        pen.strokeStyle = css(mood.hot, (1 - woke) * 0.75)
        pen.beginPath()
        pen.arc(0, 0, size * (0.4 + woke * 1.25), 0, Math.PI * 2)
        pen.stroke()
        if (woke >= 1) woke = 0
      }
      pen.lineWidth = 1.5
      pen.strokeStyle = 'rgb(143 180 200 / 0.16)'
      pen.beginPath()
      pen.arc(0, 0, size * 1.4, 0, Math.PI * 2)
      pen.stroke()
      pen.strokeStyle = css(LOOKS.done.colour, 0.85)
      pen.beginPath()
      pen.arc(0, 0, size * 1.4, -Math.PI / 2, -Math.PI / 2 + done * Math.PI * 2)
      pen.stroke()
      poles.forEach(({ satellite, at, look }) => {
        pen.fillStyle = css(look.colour, 1)
        pen.beginPath()
        pen.arc(at[0] * size, -at[1] * size, 4, 0, Math.PI * 2)
        pen.fill()
        place(marks.current.get(satellite.id), width / 2 + at[0] * size, height / 2 - at[1] * size)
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

