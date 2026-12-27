import { Canvas, useFrame, useStore, useThree } from '@react-three/fiber'
import { type RefObject, useEffect, useMemo, useRef } from 'react'
import {
  AdditiveBlending, BufferAttribute, BufferGeometry, Color, Line, LineBasicMaterial, LineLoop, type Material, MathUtils,
  Mesh, MeshBasicMaterial, type PerspectiveCamera, Ray, RingGeometry, setConsoleFunction, ShaderMaterial, Sphere, SphereGeometry,
  SRGBColorSpace, Vector2, Vector3,
} from 'three'
import { BANDS, levels } from '@/lib/levels'
import type { Phase } from '@/lib/types'
import { CALM, CYAN, EMBER, LOOKS, MAX_SATELLITES, MOODS, onOrbit, ORBIT, POSES, type Preset, PRESETS, type Rgb, type Satellite } from './pose'
import { reactor } from './reactor'

export interface SceneProps {
  phase: Phase
  around: Satellite[]
  done: number
  preset: Preset
  still: boolean
  marks: RefObject<Map<string, HTMLElement>>
}

// React Three Fiber 9 keeps its time in a THREE.Clock, and three says on every new canvas that this clock is on
// its way out. That notice is for the library, and it is the only thing dropped. The rest is printed as before.
setConsoleFunction((type, message, ...rest) => {
  if (type === 'warn' && message.startsWith('THREE.Clock:')) return
  console[type](message, ...rest)
})

const LINK_POINTS = 28
const light = ([red, green, blue]: Rgb): Color => new Color().setRGB(red, green, blue, SRGBColorSpace)
const LIGHTS = Object.fromEntries(Object.entries(LOOKS).map(([state, { colour }]) => [state, light(colour)])) as Record<keyof typeof LOOKS, Color>
const LIT = light(CYAN)
const RESTING = new Set<Phase>(['idle', 'completed', 'failed', 'awaiting_approval'])
const REACH = new Sphere(new Vector3(), 1.12)
const CALMLY = { hot: light(CALM.hot), cool: light(CALM.cool) }
const GOLD = light(EMBER)
/** How far the eye is from the core: close when it is alone, further when the steps of a plan circle it. */
const CLOSE = 6.2
const FAR = 7.4
/** While these last, signals leave the sun. Otherwise they run towards it: NEXUS is taking something in. */
const GIVING = new Set<Phase>(['executing', 'verifying', 'completed'])
const TONES = Object.fromEntries(Object.entries(MOODS).map(([phase, { hot, cool }]) => [phase, { hot: light(hot), cool: light(cool) }])) as Partial<Record<Phase, typeof CALMLY>>

/** Whether a voice, a hand or a wave is moving the core right now. */
const stirred = { until: 0 }
const loud = (): boolean => {
  let sum = 0
  for (let band = 0; band < BANDS; band += 1) sum += (levels.heard[band] ?? 0) + (levels.said[band] ?? 0)
  return sum > 0.05
}

/** Draws only as often as there is something to see. A window in the background draws nothing. */
function Ticker({ phase, preset, still, count }: { phase: Phase; preset: Preset; still: boolean; count: number }) {
  const invalidate = useThree((state) => state.invalidate)
  useEffect(() => {
    const { resting, working } = PRESETS[preset]
    const quiet = RESTING.has(phase) && count === 0
    const until = performance.now() + 1400
    let last = 0
    let frame = 0
    const tick = (now: number): void => {
      frame = requestAnimationFrame(tick)
      if (still && now > until) return cancelAnimationFrame(frame)
      // A resting core is drawn slowly, and at full pace again the moment something stirs it.
      if (now - last < 1000 / (quiet && now > stirred.until && !loud() ? resting : working) - 2) return
      last = now
      invalidate()
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [phase, preset, still, count, invalidate])
  return null
}

/**
 * A new size empties the picture, and the next one is drawn a frame later. Dragged larger or smaller,
 * the window would show no core at all. So it is drawn again at once, as it stands.
 */
function Steady() {
  const store = useStore()
  useEffect(() => store.subscribe((now, before) => {
    if (now.size !== before.size) now.gl.render(now.scene, now.camera)
  }), [store])
  return null
}

const ringShader = {
  vertexShader: /* glsl */ `varying vec2 vPlace; void main() { vPlace = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
    uniform float uDone, uShown; uniform vec3 uColour; varying vec2 vPlace;
    void main() {
      float turn = fract(atan(vPlace.x, vPlace.y) / 6.2831853 + 1.0);
      float lit = step(turn, uDone);
      float head = (1.0 - smoothstep(0.0, 0.03, abs(turn - uDone))) * step(0.001, uDone) * step(uDone, 0.999);
      gl_FragColor = vec4(uColour, (0.1 + lit * 0.75 + head * 0.4) * uShown);
      #include <colorspace_fragment>
    }`,
}

function Field({ phase, around, done, preset, still, marks }: SceneProps) {
  const { camera, size, gl } = useThree()
  const parts = useMemo(() => {
    const ring = new ShaderMaterial({
      ...ringShader,
      transparent: true,
      depthWrite: false,
      uniforms: { uDone: { value: 0 }, uShown: { value: 0 }, uColour: { value: LIT } },
    })
    const satellites = Array.from({ length: MAX_SATELLITES }, () => ({
      body: new Mesh(new SphereGeometry(0.042, 20, 14), new MeshBasicMaterial({ transparent: true, opacity: 0 })),
      halo: new Mesh(
        new RingGeometry(0.074, 0.082, 40),
        new MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false, blending: AdditiveBlending }),
      ),
      at: new Vector3(0, 0, 2),
      strength: 0,
      shown: 0,
      colour: LIGHTS.pending.clone(),
    }))
    const orbits = [0, 1, 2, 3].map((orbit) => {
      const points = Array.from({ length: 160 }, (_, index) => new Vector3(...onOrbit({ orbit, angle: (index / 160) * Math.PI * 2 }, 0)))
      return new LineLoop(new BufferGeometry().setFromPoints(points), new LineBasicMaterial({ color: light(ORBIT), transparent: true, opacity: 0, depthWrite: false }))
    })
    const links = Array.from({ length: MAX_SATELLITES * 2 }, () => {
      const geometry = new BufferGeometry()
      geometry.setAttribute('position', new BufferAttribute(new Float32Array(LINK_POINTS * 3), 3))
      return new Line(geometry, new LineBasicMaterial({ color: light(ORBIT), transparent: true, opacity: 0, depthWrite: false }))
    })
    return { core: reactor(PRESETS[preset].sparks, PRESETS[preset].nodes), ring: new Mesh(new RingGeometry(1.395, 1.403, 256), ring), satellites, orbits, links }
  }, [preset])

  useEffect(
    () => () => {
      const { core, ring, satellites, orbits, links } = parts
      const things: { geometry: BufferGeometry; material: Material | Material[] }[] = [
        core.cloud, core.threads, core.joints, core.heart, core.glow, core.dial,
        ring, ...satellites.flatMap(({ body, halo }) => [body, halo]), ...orbits, ...links,
      ]
      for (const thing of things) {
        thing.geometry.dispose()
        for (const one of [thing.material].flat()) one.dispose()
      }
    },
    [parts],
  )

  const pose = useRef({
    ...POSES.idle, flowing: 0, orbiting: 0, turning: 0, ripple: 0, said: 0, since: 0, last: phase,
    heard: new Float32Array(BANDS), level: new Float32Array(BANDS),
    hot: light(CALM.hot), cool: light(CALM.cool), ember: GOLD.clone(), touched: 0, push: 0, kick: 0, running: 0, way: 1,
  })
  const hand = useRef({ x: 0, y: 0, at: new Vector2(), over: false, held: false, from: 0, push: 0 })
  useEffect(() => {
    if (still) return
    const canvas = gl.domElement
    const ray = new Ray()
    const hit = new Vector3()
    const touch = parts.core.cloud.material.uniforms['uTouch']!.value as Vector3
    const move = ({ clientX, clientY }: PointerEvent): void => {
      const box = canvas.getBoundingClientRect()
      const now = hand.current
      now.x = clientX / innerWidth - 0.5
      now.y = clientY / innerHeight - 0.5
      now.at.set(((clientX - box.left) / box.width) * 2 - 1, 1 - ((clientY - box.top) / box.height) * 2)
      ray.origin.setFromMatrixPosition(camera.matrixWorld)
      ray.direction.set(now.at.x, now.at.y, 0.5).unproject(camera).sub(ray.origin).normalize()
      now.over = ray.intersectSphere(REACH, hit) !== null
      if (now.over) touch.copy(hit).normalize()
      // Dragging turns the core, and letting go lets it run out.
      if (now.held) now.push += (clientX - now.from) * 0.012
      now.from = clientX
      stirred.until = performance.now() + 2500
    }
    const press = (event: PointerEvent): void => {
      if (event.target !== canvas) return
      move(event)
      hand.current.held = true
      // A tap on the core sends one wave over it.
      if (hand.current.over && pose.current.ripple === 0) {
        pose.current.ripple = 0.001
        pose.current.kick = 1
      }
    }
    const release = (): void => {
      hand.current.held = false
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
  }, [still, gl, camera, parts])

  useFrame(({ clock }, lag) => {
    const now = pose.current
    const step = Math.min(lag, 0.1)
    const calm = still ? 0 : 1
    if (now.last !== phase) {
      // Called from rest: one wave over the core and a short swell, so the eye sees that it woke.
      const woke = phase === 'listening' && (now.last === 'idle' || now.last === 'completed' || now.last === 'failed')
      now.last = phase
      now.since = 0
      if (phase === 'completed' || woke) now.ripple = 0.001
      if (woke && !still) now.kick = 1
    }
    now.since += step
    const goal = POSES[phase]
    for (const key of ['stand', 'comb', 'flow', 'energy', 'scan'] as const) now[key] = MathUtils.damp(now[key], goal[key], still ? 12 : 3.2, step)
    now.push = MathUtils.damp(now.push + hand.current.push, 0, 1.6, step)
    hand.current.push = 0
    now.kick = MathUtils.damp(now.kick, 0, 2.4, step)
    now.flowing += (now.flow + now.kick * 1.5) * step * calm
    now.orbiting += step * calm
    now.turning += step * calm * (0.05 + now.flow * 0.09 + now.push)
    now.ripple = now.ripple > 0 && calm ? Math.min(1, now.ripple + step * 0.75) : 0
    if (now.ripple >= 1) now.ripple = 0
    now.touched = MathUtils.damp(now.touched, hand.current.over && calm ? 1 : 0, 6, step)

    let said = 0
    let sound = 0
    for (let band = 0; band < BANDS; band += 1) {
      const target = levels.heard[band] ?? 0
      const before = now.heard[band] ?? 0
      // Fast up, slow down, like the needle of a meter.
      now.heard[band] = MathUtils.damp(before, target, target > before ? 26 : 7, step)
      const both = Math.max(target, levels.said[band] ?? 0)
      const shown = now.level[band] ?? 0
      now.level[band] = MathUtils.damp(shown, both, both > shown ? 30 : 9, step)
      said += levels.said[band] ?? 0
      sound += now.level[band] ?? 0
    }
    now.said = MathUtils.damp(now.said, Math.min(1, (said / BANDS) * 2.2), 14, step)

    const mood = TONES[phase] ?? CALMLY
    const ease = 1 - Math.exp(-4 * step)
    parts.core.hot.copy(now.hot.lerp(mood.hot, ease))
    parts.core.cool.copy(now.cool.lerp(mood.cool, ease))
    parts.core.ember.copy(now.ember.lerp(TONES[phase]?.hot ?? GOLD, ease))
    // Signals run along the threads: towards the sun while NEXUS listens and thinks, away from it while it
    // speaks and acts. The more it has to do, the more threads carry one.
    now.way = MathUtils.damp(now.way, now.said > 0.05 || GIVING.has(phase) ? -1 : 1, 5, step)
    now.running += step * calm * now.way * (0.5 + now.flow * 1.6 + now.kick)
    parts.core.signals.uRun.value = now.running
    parts.core.signals.uSignal.value = Math.min(1, now.comb * 0.8 + now.said * 0.6 + now.kick * 0.7 + (sound / BANDS) * 1.5)

    const breath = still ? 0 : Math.sin(clock.elapsedTime * 0.9)
    const uniform = parts.core.cloud.material.uniforms
    uniform['uFlow']!.value = now.flowing
    uniform['uTurn']!.value = now.turning
    uniform['uSwell']!.value = now.stand + breath * 0.025 + now.kick * 0.25
    uniform['uOrder']!.value = now.comb
    uniform['uEnergy']!.value = now.energy
    uniform['uPixel']!.value = (size.height * gl.getPixelRatio()) / (2 * Math.tan(MathUtils.degToRad((camera as PerspectiveCamera).fov) / 2))
    uniform['uScan']!.value = now.scan
    uniform['uScanAt']!.value = still ? 0 : Math.sin(clock.elapsedTime * 1.5) * 1.05
    uniform['uRipple']!.value = now.ripple
    uniform['uSaid']!.value = now.said
    uniform['uTouched']!.value = now.touched
    ;(uniform['uHeard']!.value as Float32Array).set(now.heard)

    const facing = camera.quaternion
    const heart = parts.core.heart.material.uniforms
    heart['uFlow']!.value = now.flowing
    heart['uEnergy']!.value = now.energy
    heart['uSaid']!.value = now.said
    parts.core.heart.scale.setScalar(1 + breath * 0.02 + now.kick * 0.12)
    parts.core.glow.material.uniforms['uPower']!.value = 0.35 + now.energy * 0.65 + now.said * 0.9 + (sound / BANDS) * 0.8 + now.kick * 0.5
    parts.core.glow.quaternion.copy(facing)
    ;(parts.core.dial.material.uniforms['uLevel']!.value as Float32Array).set(now.level)
    parts.core.dial.quaternion.copy(facing)

    const poles = uniform['uPoles']!.value as Vector3[]
    const tints = uniform['uTints']!.value as { x: number; y: number; z: number; w: number }[]
    parts.satellites.forEach((moon, index) => {
      const satellite = around[index]
      const look = LOOKS[satellite?.state ?? 'pending']
      moon.shown = MathUtils.damp(moon.shown, satellite ? 1 : 0, 5, step)
      // Waiting for a person is a slow breath in amber, never an alarm.
      const waiting = satellite?.state === 'waiting' && calm ? 0.72 + Math.sin(clock.elapsedTime * 2.1) * 0.28 : 1
      moon.strength = MathUtils.damp(moon.strength, satellite ? look.pull * waiting : 0, 5, step)
      moon.colour.lerp(LIGHTS[satellite?.state ?? 'pending'], 1 - Math.exp(-6 * step))
      if (satellite) moon.at.set(...onOrbit(satellite, now.orbiting))
      moon.body.position.copy(moon.at)
      moon.halo.position.copy(moon.at)
      moon.halo.quaternion.copy(facing)
      const active = satellite?.state === 'running' || satellite?.state === 'verifying' || satellite?.state === 'waiting'
      moon.halo.scale.setScalar(active && calm ? 1 + ((clock.elapsedTime * 0.7) % 1) * 0.9 : 1)
      moon.halo.material.opacity = moon.shown * (active && calm ? 1 - ((clock.elapsedTime * 0.7) % 1) : 0.35)
      moon.halo.material.color.copy(moon.colour)
      moon.body.material.color.copy(moon.colour)
      moon.body.material.opacity = moon.shown * (satellite?.state === 'pending' ? 0.55 : 1)
      poles[index]?.copy(moon.at)
      const tint = tints[index]
      if (tint) Object.assign(tint, { x: moon.colour.r, y: moon.colour.g, z: moon.colour.b, w: moon.strength })

      const mark = satellite && marks.current.get(satellite.id)
      if (mark) {
        const seen = moon.at.clone().project(camera)
        mark.style.transform = `translate(${((seen.x + 1) / 2) * size.width}px, ${((1 - seen.y) / 2) * size.height}px)`
        mark.style.opacity = String(moon.shown * (moon.at.z < 0 && Math.hypot(moon.at.x, moon.at.y) < 1 ? 0.15 : 1))
      }
    })

    parts.orbits.forEach((orbit, index) => {
      const used = around.some((satellite) => satellite.orbit === index)
      orbit.material.opacity = MathUtils.damp(orbit.material.opacity, used ? 0.16 : 0, 4, step)
      orbit.visible = orbit.material.opacity > 0.004
    })

    let used = 0
    around.forEach((satellite, index) => {
      for (const need of satellite.needs) {
        const line = parts.links[used]
        const from = parts.satellites[need]?.at
        const to = parts.satellites[index]?.at
        if (!line || !from || !to) continue
        used += 1
        curve(line.geometry.getAttribute('position') as BufferAttribute, from, to)
        const ready = around[need]?.state === 'done' || around[need]?.state === 'already'
        line.material.color.copy(ready ? LIT : LIGHTS.pending)
        line.material.opacity = MathUtils.damp(line.material.opacity, ready ? 0.6 : 0.28, 5, step)
      }
    })
    parts.links.forEach((line, index) => {
      if (index >= used) line.material.opacity = 0
      line.visible = line.material.opacity > 0
    })

    const ring = parts.ring.material.uniforms
    ring['uDone']!.value = MathUtils.damp(ring['uDone']!.value as number, done, 4, step)
    ring['uShown']!.value = MathUtils.damp(ring['uShown']!.value as number, around.length ? 1 : 0, 4, step)
    parts.ring.quaternion.copy(facing)
    parts.ring.visible = (ring['uShown']!.value as number) > 0.004

    // With nothing around it the core comes closer. A plan needs room for its steps, so it steps back.
    camera.position.z = MathUtils.damp(camera.position.z, around.length ? FAR : CLOSE, 1.8, step)
    camera.position.x = MathUtils.damp(camera.position.x, hand.current.x * 0.9 * calm, 2.2, step)
    camera.position.y = MathUtils.damp(camera.position.y, -0.05 - hand.current.y * 0.6 * calm, 2.2, step)
    camera.lookAt(0, -0.2, 0)
  })

  return (
    <>
      <primitive object={parts.core.glow} />
      <primitive object={parts.core.heart} />
      <primitive object={parts.core.dial} />
      <primitive object={parts.core.threads} />
      <primitive object={parts.core.joints} />
      <primitive object={parts.core.cloud} />
      <primitive object={parts.ring} />
      {parts.orbits.map((orbit) => <primitive key={orbit.uuid} object={orbit} />)}
      {parts.links.map((line) => <primitive key={line.uuid} object={line} />)}
      {parts.satellites.map(({ body, halo }) => (
        <group key={body.uuid}>
          <primitive object={body} />
          <primitive object={halo} />
        </group>
      ))}
    </>
  )
}

/** A link bends outwards, so it never crosses the core. */
function curve(points: BufferAttribute, from: Vector3, to: Vector3): void {
  const middle = from.clone().add(to).multiplyScalar(0.5)
  const reach = Math.max(1.6, middle.length() * 1.15)
  middle.setLength(middle.length() < 0.05 ? 0 : reach)
  for (let index = 0; index < LINK_POINTS; index += 1) {
    const t = index / (LINK_POINTS - 1)
    const a = (1 - t) ** 2
    const b = 2 * t * (1 - t)
    const c = t ** 2
    points.setXYZ(index, a * from.x + b * middle.x + c * to.x, a * from.y + b * middle.y + c * to.y, a * from.z + b * middle.z + c * to.z)
  }
  points.needsUpdate = true
}

export default function Scene(props: SceneProps & { onFail: () => void }) {
  const { preset, onFail } = props
  return (
    <Canvas
      flat
      frameloop="demand"
      dpr={[1, PRESETS[preset].density]}
      camera={{ position: [0, -0.05, CLOSE], fov: 34, near: 0.1, far: 30 }}
      gl={{ antialias: preset !== 'eco', alpha: true, powerPreference: 'low-power' }}
      onCreated={({ gl }) => gl.domElement.addEventListener('webglcontextlost', onFail, { once: true })}
      aria-hidden
    >
      <Ticker phase={props.phase} preset={preset} still={props.still} count={props.around.length} />
      <Steady />
      <Field {...props} />
    </Canvas>
  )
}
