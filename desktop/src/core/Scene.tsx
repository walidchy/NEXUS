import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { type RefObject, useEffect, useMemo, useRef } from 'react'
import {
  AdditiveBlending, BufferAttribute, BufferGeometry, Color, Line, LineBasicMaterial, LineLoop, type Material, MathUtils,
  Mesh, MeshBasicMaterial, RingGeometry, ShaderMaterial, SphereGeometry, SRGBColorSpace, Vector3,
} from 'three'
import { BANDS, levels } from '@/lib/levels'
import type { Phase } from '@/lib/types'
import { needleGeometry, needleMaterial } from './needles'
import { CYAN, LOOKS, MAX_SATELLITES, onOrbit, POSES, type Preset, PRESETS, type Rgb, type Satellite } from './pose'

export interface SceneProps {
  phase: Phase
  around: Satellite[]
  done: number
  preset: Preset
  still: boolean
  marks: RefObject<Map<string, HTMLElement>>
}

const LINK_POINTS = 28
const light = ([red, green, blue]: Rgb): Color => new Color().setRGB(red, green, blue, SRGBColorSpace)
const LIGHTS = Object.fromEntries(Object.entries(LOOKS).map(([state, { colour }]) => [state, light(colour)])) as Record<keyof typeof LOOKS, Color>
const LIT = light(CYAN)
const RESTING = new Set<Phase>(['idle', 'completed', 'failed', 'awaiting_approval'])

/** Draws only as often as there is something to see. A window in the background draws nothing. */
function Ticker({ phase, preset, still, count }: { phase: Phase; preset: Preset; still: boolean; count: number }) {
  const invalidate = useThree((state) => state.invalidate)
  useEffect(() => {
    const { resting, working } = PRESETS[preset]
    const wait = 1000 / (RESTING.has(phase) && count === 0 ? resting : working)
    const until = performance.now() + 1400
    let last = 0
    let frame = 0
    const tick = (now: number): void => {
      frame = requestAnimationFrame(tick)
      if (still && now > until) return cancelAnimationFrame(frame)
      if (now - last < wait - 2) return
      last = now
      invalidate()
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [phase, preset, still, count, invalidate])
  return null
}

const ringShader = {
  vertexShader: /* glsl */ `varying vec2 vPlace; void main() { vPlace = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
    uniform float uDone, uShown; uniform vec3 uColour; varying vec2 vPlace;
    void main() {
      float turn = fract(atan(vPlace.x, vPlace.y) / 6.2831853 + 1.0);
      float lit = step(turn, uDone);
      float head = smoothstep(0.03, 0.0, abs(turn - uDone)) * step(0.001, uDone) * step(uDone, 0.999);
      gl_FragColor = vec4(uColour, (0.1 + lit * 0.75 + head * 0.4) * uShown);
      #include <colorspace_fragment>
    }`,
}

function Field({ phase, around, done, preset, still, marks }: SceneProps) {
  const { camera, size } = useThree()
  const parts = useMemo(() => {
    const material = needleMaterial()
    const { needles } = PRESETS[preset]
    material.uniforms['uSize']!.value = 0.0275 * Math.sqrt(7600 / needles) ** 0.6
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
      return new LineLoop(new BufferGeometry().setFromPoints(points), new LineBasicMaterial({ color: '#8fb4c8', transparent: true, opacity: 0, depthWrite: false }))
    })
    const links = Array.from({ length: MAX_SATELLITES * 2 }, () => {
      const geometry = new BufferGeometry()
      geometry.setAttribute('position', new BufferAttribute(new Float32Array(LINK_POINTS * 3), 3))
      return new Line(geometry, new LineBasicMaterial({ color: '#8fb4c8', transparent: true, opacity: 0, depthWrite: false }))
    })
    return {
      geometry: needleGeometry(needles),
      material,
      heart: new Mesh(new SphereGeometry(0.93, 48, 32), new MeshBasicMaterial({ color: '#05080a' })),
      ring: new Mesh(new RingGeometry(1.395, 1.403, 256), ring),
      satellites,
      orbits,
      links,
    }
  }, [preset])

  useEffect(
    () => () => {
      const { geometry, material, heart, ring, satellites, orbits, links } = parts
      const things: { geometry: BufferGeometry; material: Material | Material[] }[] = [
        heart, ring, ...satellites.flatMap(({ body, halo }) => [body, halo]), ...orbits, ...links,
      ]
      geometry.dispose()
      material.dispose()
      for (const thing of things) {
        thing.geometry.dispose()
        for (const one of [thing.material].flat()) one.dispose()
      }
    },
    [parts],
  )

  const pose = useRef({ ...POSES.idle, flowing: 0, orbiting: 0, turning: 0, ripple: 0, heard: new Float32Array(BANDS), said: 0, since: 0, last: phase })
  const aim = useRef({ x: 0, y: 0 })
  useEffect(() => {
    if (still) return
    const move = ({ clientX, clientY }: PointerEvent): void => {
      aim.current = { x: clientX / innerWidth - 0.5, y: clientY / innerHeight - 0.5 }
    }
    addEventListener('pointermove', move, { passive: true })
    return () => removeEventListener('pointermove', move)
  }, [still])

  useFrame(({ clock }, lag) => {
    const now = pose.current
    const step = Math.min(lag, 0.1)
    const calm = still ? 0 : 1
    if (now.last !== phase) {
      now.last = phase
      now.since = 0
      if (phase === 'completed') now.ripple = 0.001
    }
    now.since += step
    const goal = POSES[phase]
    for (const key of ['stand', 'comb', 'flow', 'energy', 'scan'] as const) now[key] = MathUtils.damp(now[key], goal[key], still ? 12 : 3.2, step)
    now.flowing += now.flow * step * calm
    now.orbiting += step * calm
    now.turning += step * calm * (0.035 + now.flow * 0.05)
    now.ripple = now.ripple > 0 && calm ? Math.min(1, now.ripple + step * 0.75) : 0
    if (now.ripple >= 1) now.ripple = 0

    let said = 0
    for (let band = 0; band < BANDS; band += 1) {
      const target = phase === 'listening' ? (levels.heard[band] ?? 0) : 0
      const before = now.heard[band] ?? 0
      // Fast up, slow down, like the needle of a meter.
      now.heard[band] = MathUtils.damp(before, target, target > before ? 26 : 7, step)
      said += levels.said[band] ?? 0
    }
    now.said = MathUtils.damp(now.said, Math.min(1, (said / BANDS) * 2.2), 14, step)

    const uniform = parts.material.uniforms
    uniform['uFlow']!.value = now.flowing
    uniform['uTurn']!.value = now.turning
    uniform['uStand']!.value = now.stand + (still ? 0 : Math.sin(clock.elapsedTime * 0.7) * 0.02)
    uniform['uComb']!.value = now.comb
    uniform['uEnergy']!.value = now.energy
    uniform['uScan']!.value = now.scan
    uniform['uScanAt']!.value = still ? 0 : Math.sin(clock.elapsedTime * 1.5) * 1.05
    uniform['uRipple']!.value = now.ripple
    uniform['uSaid']!.value = now.said
    ;(uniform['uHeard']!.value as Float32Array).set(now.heard)

    const poles = uniform['uPoles']!.value as Vector3[]
    const tints = uniform['uTints']!.value as { x: number; y: number; z: number; w: number }[]
    const facing = camera.quaternion
    parts.satellites.forEach((moon, index) => {
      const satellite = around[index]
      const look = LOOKS[satellite?.state ?? 'pending']
      moon.shown = MathUtils.damp(moon.shown, satellite ? 1 : 0, 5, step)
      // Waiting for a person is a slow breath in amber, never an alarm.
      const breath = satellite?.state === 'waiting' && calm ? 0.72 + Math.sin(clock.elapsedTime * 2.1) * 0.28 : 1
      moon.strength = MathUtils.damp(moon.strength, satellite ? look.pull * breath : 0, 5, step)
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
      orbit.material.opacity = MathUtils.damp(orbit.material.opacity, used ? 0.16 : index === 0 ? 0.05 : 0, 4, step)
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
    ring['uShown']!.value = MathUtils.damp(ring['uShown']!.value as number, around.length ? 1 : 0.35, 4, step)
    parts.ring.quaternion.copy(facing)

    camera.position.x = MathUtils.damp(camera.position.x, aim.current.x * 0.7 * calm, 2.2, step)
    camera.position.y = MathUtils.damp(camera.position.y, -0.05 - aim.current.y * 0.45 * calm, 2.2, step)
    camera.lookAt(0, -0.2, 0)
  })

  return (
    <>
      <primitive object={parts.heart} />
      <mesh geometry={parts.geometry} material={parts.material} frustumCulled={false} />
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
      camera={{ position: [0, -0.05, 7.4], fov: 34, near: 0.1, far: 30 }}
      gl={{ antialias: preset !== 'eco', alpha: true, powerPreference: 'low-power' }}
      onCreated={({ gl }) => gl.domElement.addEventListener('webglcontextlost', onFail, { once: true })}
      aria-hidden
    >
      <Ticker phase={props.phase} preset={preset} still={props.still} count={props.around.length} />
      <Field {...props} />
    </Canvas>
  )
}
