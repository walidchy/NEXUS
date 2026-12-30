import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { type RefObject, useCallback, useEffect, useMemo, useRef } from 'react'
import { MathUtils, setConsoleFunction, Vector2, Vector3 } from 'three'
import { BANDS, levels } from '@/lib/levels'
import type { Phase } from '@/lib/types'
import { Cost } from './cost'
import { watch } from './pace'
import { costly, type Preset, PRESETS, type Satellite } from './pose'
import { Synapse } from './synapse'

export interface SceneProps {
  phase: Phase
  around: Satellite[]
  done: number
  /** How many memories the user keeps: one gold light for each. */
  kept: number
  preset: Preset
  /** On battery it draws less often. */
  sparing?: boolean
  still: boolean
  marks: RefObject<Map<string, HTMLElement>>
}

// React Three Fiber 9 keeps its time in a THREE.Clock, and three says on every new canvas that this clock is on
// its way out. That notice is for the library, and it is the only thing dropped. The rest is printed as before.
setConsoleFunction((type, message, ...rest) => {
  if (type === 'warn' && message.startsWith('THREE.Clock:')) return
  console[type](message, ...rest)
})

/** How often it is drawn while somebody works in another window, and it only drifts. */
const ASIDE = 15
/** The share of the shorter side the core fills: less when the steps of a plan stand around it. */
const ALONE = 1
const WITH_PLAN = 0.88

/** Until when a hand moves the core. */
const stirred = { until: 0 }
const loud = (): boolean => {
  let sum = 0
  for (let band = 0; band < BANDS; band += 1) sum += (levels.heard[band] ?? 0) + (levels.said[band] ?? 0)
  return sum > 0.05
}

/** The phases in which a model may be at work on this computer. */
const AT_WORK = new Set<Phase>(['understanding', 'planning', 'executing', 'verifying'])

interface Pace { phase: Phase; preset: Preset; sparing: boolean; still: boolean; count: number; core: Synapse; cost: Cost; onLag: () => void }

/**
 * Draws only as often as there is something to see. A voice, a hand and a wave are followed at full pace. A core that
 * drifts or thinks is drawn half as often: a model that works on the same small computer needs what is left. A
 * window in the background draws nothing.
 */
function Ticker({ phase, preset, sparing, still, count, core, cost, onLag }: Pace) {
  const invalidate = useThree((state) => state.invalidate)
  useEffect(() => {
    const { lag } = PRESETS[preset]
    const { resting, working } = PRESETS[sparing && (preset === 'balanced' || preset === 'steady') ? 'eco' : preset]
    const until = performance.now() + 1400
    let last = 0
    let frame = 0
    let slow = watch(lag)
    const tick = (now: number): void => {
      frame = requestAnimationFrame(tick)
      if (still && now > until) return cancelAnimationFrame(frame)
      // A window behind another one is given few turns to draw, and a model at work takes some of them. Neither says
      // anything about the graphics card.
      if (!document.hasFocus() || AT_WORK.has(phase)) slow = watch(lag)
      // The card can keep up and still have too much to do with it, which a laptop pays for with heat and with a slower
      // processor. The same picture less often is the answer to that, and never a smaller net.
      else if (slow(now) || (preset === 'balanced' && cost.each !== null && costly(preset, cost.each))) onLag()
      const lively = phase === 'listening' || now < stirred.until || core.stirred || loud()
      if (now - last < 1000 / (lively ? working : document.hasFocus() ? resting : ASIDE) - 2) return
      last = now
      invalidate()
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [phase, preset, sparing, still, count, core, cost, invalidate, onLag])
  return null
}

function Field({ phase, around, done, kept, preset, sparing = false, still, marks, core, onLag }: SceneProps & { core: Synapse; onLag: () => void }) {
  const gl = useThree((state) => state.gl)
  const size = useThree((state) => state.size)
  const hand = useRef({ x: 0, y: 0, over: false, held: false, from: 0 })
  const fit = useRef(ALONE)

  useEffect(() => {
    if (still) return
    const canvas = gl.domElement
    const now = hand.current
    const move = ({ clientX, clientY }: PointerEvent): void => {
      const box = canvas.getBoundingClientRect()
      now.x = ((clientX - box.left) / box.width) * 2 - 1
      now.y = 1 - ((clientY - box.top) / box.height) * 2
      now.over = Math.abs(now.x) < 1 && Math.abs(now.y) < 1
      // Dragging turns the core, and letting go lets it run out.
      if (now.held) core.turn((clientX - now.from) * 0.006)
      now.from = clientX
      stirred.until = performance.now() + 2500
    }
    const press = (event: PointerEvent): void => {
      if (event.target !== canvas) return
      move(event)
      now.held = true
      // A tap on the core sends one wave through it.
      const box = canvas.getBoundingClientRect()
      if (Math.hypot(now.x * box.width, now.y * box.height) < Math.min(box.width, box.height) * 0.8) core.tap()
    }
    const release = (): void => {
      now.held = false
    }
    addEventListener('pointermove', move, { passive: true })
    addEventListener('pointerdown', press, { passive: true })
    addEventListener('pointerup', release, { passive: true })
    addEventListener('pointercancel', release, { passive: true })
    return () => {
      removeEventListener('pointermove', move)
      removeEventListener('pointerdown', press)
      removeEventListener('pointerup', release)
      removeEventListener('pointercancel', release)
    }
  }, [still, gl, core])

  const cost = useMemo(() => new Cost(gl.getContext() as WebGL2RenderingContext), [gl])
  const pixels = useRef(new Vector2())
  const draw = useCallback(() => {
    const { x, y } = gl.getDrawingBufferSize(pixels.current)
    if (x > 1 && y > 1) cost.of(() => core.draw(gl, x, y, fit.current))
  }, [gl, core, cost])

  // A new size empties the picture, and the next one is drawn a frame later. Dragged larger or smaller,
  // the window would show no core at all. So it is drawn again at once, as it stands.
  useEffect(() => {
    cost.forget()
    draw()
  }, [draw, cost, size])

  const at = useRef(new Vector3())
  // With a priority of its own, this takes the drawing over from React Three Fiber.
  useFrame((_, lag) => {
    core.step(lag, { phase, around, done, kept, still, heard: levels.heard, said: levels.said, hand: hand.current })
    fit.current = MathUtils.damp(fit.current, around.length ? WITH_PLAN : ALONE, 1.8, Math.min(lag, 0.1))
    draw()
    around.forEach(({ id }, index) => {
      const mark = marks.current.get(id)
      if (!mark) return
      const shown = core.mark(index, at.current)
      mark.style.transform = `translate(${at.current.x * size.width}px, ${at.current.y * size.height}px)`
      mark.style.opacity = String(shown)
    })
  }, 1)
  return <Ticker phase={phase} preset={preset} sparing={sparing} still={still} count={around.length} core={core} cost={cost} onLag={onLag} />
}

export default function Scene(props: SceneProps & { onFail: () => void; onLag: () => void }) {
  const { preset, onFail } = props
  const core = useMemo(() => new Synapse(preset), [preset])
  useEffect(() => () => core.dispose(), [core])
  return (
    <Canvas
      flat
      frameloop="demand"
      dpr={[Math.min(1, PRESETS[preset].density), PRESETS[preset].density]}
      // The size of its box as laid out, not as it looks while the overlay grows: that would stay wrong afterwards.
      resize={{ scroll: false, offsetSize: true }}
      gl={{ antialias: false, alpha: true, depth: false, powerPreference: 'low-power' }}
      onCreated={({ gl }) => gl.domElement.addEventListener('webglcontextlost', onFail, { once: true })}
      aria-hidden
    >
      <Field {...props} core={core} />
    </Canvas>
  )
}
