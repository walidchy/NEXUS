import { useEffect, useRef } from 'react'
import { BANDS, levels } from '@/lib/levels'
import { CALM, LOOKS, MOODS, onOrbit, POSES, type Rgb } from './pose'
import type { SceneProps } from './Scene'

const COUNT = 1150
const GOLDEN = Math.PI * (3 - Math.sqrt(5))
const css = ([red, green, blue]: Rgb, alpha: number): string => `rgb(${red * 255} ${green * 255} ${blue * 255} / ${alpha})`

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
    const resize = new ResizeObserver(() => {
      board.width = board.clientWidth
      board.height = board.clientHeight
    })
    resize.observe(board)
    let frame = 0
    let last = 0
    let time = 0
    const now = { ...POSES.idle }
    let was = latest.current.phase
    let woke = 0
    const draw = (stamp: number): void => {
      frame = requestAnimationFrame(draw)
      const { phase, around, done, still, marks } = latest.current
      if (stamp - last < (still ? 250 : 41)) return
      const step = Math.min((stamp - last) / 1000, 0.1)
      last = stamp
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
      let sound = 0
      for (let band = 0; band < BANDS; band += 1) sound += Math.max(levels.heard[band] ?? 0, levels.said[band] ?? 0) / BANDS

      // The sun, and the light around it.
      const glow = pen.createRadialGradient(0, 0, 0, 0, 0, size * 1.7)
      glow.addColorStop(0, css(mood.hot, 0.1 + now.energy * 0.14 + sound * 0.35))
      glow.addColorStop(1, css(mood.hot, 0))
      pen.fillStyle = glow
      pen.fillRect(-size * 1.7, -size * 1.7, size * 3.4, size * 3.4)
      const sun = pen.createRadialGradient(-size * 0.08, -size * 0.08, 0, 0, 0, size * 0.34)
      sun.addColorStop(0, css([1, 1, 1], 0.5 + now.energy * 0.4))
      sun.addColorStop(0.55, css(mood.hot, 0.9))
      sun.addColorStop(1, css(mood.cool, 0.9))
      pen.fillStyle = sun
      pen.beginPath()
      pen.arc(0, 0, size * (0.34 + sound * 0.06), 0, Math.PI * 2)
      pen.fill()

      // The dial: sound as it is heard or spoken, the same on both sides.
      pen.lineWidth = Math.max(1.5, size * 0.022)
      for (let bar = 0; bar < 60; bar += 1) {
        const half = Math.abs((bar / 60) * 2 - 1)
        const band = Math.min(BANDS - 1, Math.floor(half * BANDS))
        const level = Math.max(levels.heard[band] ?? 0, levels.said[band] ?? 0)
        const turn = (bar / 60) * Math.PI * 2 + Math.PI / 2
        pen.strokeStyle = css(mood.hot, 0.2 + level * 0.8)
        pen.beginPath()
        pen.moveTo(Math.cos(turn) * size * 0.58, Math.sin(turn) * size * 0.58)
        pen.lineTo(Math.cos(turn) * size * (0.6 + level * 0.3), Math.sin(turn) * size * (0.6 + level * 0.3))
        pen.stroke()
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
        let light = (0.22 + now.energy * 0.5) * (0.35 + (z + 1) * 0.33) + heard * 0.5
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

