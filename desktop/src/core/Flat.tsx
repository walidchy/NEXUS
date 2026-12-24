import { useEffect, useRef } from 'react'
import { BANDS, levels } from '@/lib/levels'
import { LOOKS, onOrbit, POSES, type Rgb } from './pose'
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
    const draw = (stamp: number): void => {
      frame = requestAnimationFrame(draw)
      const { phase, around, done, still, marks } = latest.current
      if (stamp - last < (still ? 250 : 41)) return
      const step = Math.min((stamp - last) / 1000, 0.1)
      last = stamp
      if (!still) time += step
      for (const key of ['stand', 'comb', 'flow', 'energy', 'scan'] as const) now[key] += (POSES[phase][key] - now[key]) * Math.min(1, step * 4)
      const { width, height } = board
      const size = Math.min(width, height) * 0.23
      pen.setTransform(1, 0, 0, 1, width / 2, height / 2)
      pen.clearRect(-width / 2, -height / 2, width, height)
      pen.lineCap = 'round'
      const poles = around.map((satellite) => ({ satellite, at: onOrbit(satellite, time), look: LOOKS[satellite.state] }))
      for (let index = 0; index < COUNT; index += 1) {
        const y = 1 - (2 * (index + 0.5)) / COUNT
        const ring = Math.sqrt(1 - y * y)
        const turn = index * GOLDEN + time * (0.05 + now.flow * 0.08)
        const x = Math.cos(turn) * ring
        const z = Math.sin(turn) * ring
        if (z < -0.12) continue
        const band = Math.min(BANDS - 1, Math.floor(Math.abs(y) * BANDS))
        const heard = phase === 'listening' ? (levels.heard[band] ?? 0) : 0
        let stand = now.stand + heard
        // Lit from the upper left in cyan and from the lower right in blue, like the real scene.
        const key = Math.max(0, -x * 0.5 + y * 0.68 + z * 0.55) ** 2
        const fill = Math.max(0, x * 0.75 - y * 0.35 + z * 0.4) ** 2
        const share = key / (key + fill + 0.001)
        let colour: Rgb = [0.25 + share * 0.05, 0.5 + share * 0.38, 0.92]
        let light = (0.1 + (key + fill * 0.7) * 1.05 * now.energy) * (0.5 + z * 0.5)
        for (const { at, look } of poles) {
          const near = Math.max(0, (x * at[0] + y * at[1] + z * at[2]) / Math.hypot(...at)) ** 7 * look.pull
          if (near < 0.05) continue
          stand += near
          colour = look.colour
          light += near * 0.6
        }
        light += heard * 0.6
        const drift = Math.sin(y * 3 + time * now.flow * 2) * (1 - now.comb) + now.comb * (Math.sin(y * 15) > 0 ? 1 : -1)
        const rise = Math.min(1, stand)
        const length = size * (0.085 + rise * 0.12)
        const across = [-z * drift, 0.2 * (1 - now.comb) * Math.cos(turn * 2)] as const
        const dx = across[0] * (1 - rise) + x * rise
        const dy = across[1] * (1 - rise) + y * rise
        pen.strokeStyle = css(colour, Math.min(1, light))
        pen.lineWidth = 1 + z
        pen.beginPath()
        pen.moveTo(x * size - dx * length * 0.5, -y * size + dy * length * 0.5)
        pen.lineTo(x * size + dx * length, -y * size - dy * length)
        pen.stroke()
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

