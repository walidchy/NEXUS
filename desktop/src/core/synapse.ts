import {
  AdditiveBlending, Color, Group, Mesh, MathUtils, PerspectiveCamera, PlaneGeometry, Points, Scene, ShaderMaterial, SphereGeometry, SRGBColorSpace, Vector2, Vector3, Vector4,
  type WebGLRenderer,
} from 'three'
import { BANDS } from '@/lib/levels'
import type { Phase } from '@/lib/types'
import { Lens } from './lens'
import { around, chance, HEART, join, type Kind, weave } from './net'
import { LOOKS, MAX_SATELLITES, MOODS, POSES, type Preset, PRESETS, type Rgb, type Satellite, seat } from './pose'
import {
  AIR, COMMON, DUST, DUST_PLACE, DUST_SHADE, NERVE, NODE, PAST, PLACE, PLAN_DOT, PLAN_LINE, PLAN_PLACE, PLAN_SHADE, SHADE, SHELL_DOT, SHELL_LINE, SHELL_PLACE, SHELL_SHADE, THREAD, TICK, TRACES, TRAIL,
} from './shades'
import { type Light, lights, type Strand, strands } from './strands'

/** Everything the core is told. It shows this and nothing else. */
export interface Told {
  phase: Phase
  around: readonly Satellite[]
  /** The share of the plan that is finished. */
  done: number
  /** How many memories the user keeps. */
  kept: number
  still: boolean
  heard: Float32Array
  said: Float32Array
  /** The pointer over the picture, from -1 to 1 on both sides. */
  hand: { x: number; y: number; over: boolean }
}

/** How far the eye is from the core, and how much of it is seen: half of the shorter side, in units of the core. */
const AWAY = 6.2
const EXTENT = 1.62
const GROUP: Record<Kind, number> = { nerve: 0, bridge: 1, feeler: 2 }
/** While these last, sparks leave the heart. Otherwise they run towards it: NEXUS is taking something in. */
const GIVING = new Set<Phase>(['executing', 'verifying', 'completed', 'idle'])
const RESTING = new Set<Phase>(['idle', 'completed', 'failed'])
const NOBODY = -1

const light = ([red, green, blue]: Rgb): Color => new Color().setRGB(red, green, blue, SRGBColorSpace)
const LIGHTS = Object.fromEntries(Object.entries(LOOKS).map(([state, { colour }]) => [state, light(colour)])) as Record<keyof typeof LOOKS, Color>
const TONES = new Map(Object.entries(MOODS).map(([phase, { hot }]) => [phase, light(hot)]))

const signals = () => ({
  uSize: { value: new Vector2(1, 1) }, uPixel: { value: 1 }, uSpan: { value: 1 }, uHand: { value: new Vector3() }, uMood: { value: new Vector4(1, 1, 1, 0) },
  uTime: { value: 0 }, uFlow: { value: 0 }, uRun: { value: 0 }, uWay: { value: 1 }, uEnergy: { value: 0 }, uComb: { value: 0 }, uTwist: { value: 0 },
  uSwell: { value: 0 }, uScan: { value: 0 }, uScanAt: { value: 0 }, uWake: { value: 0 }, uFail: { value: 0 }, uKick: { value: 0 }, uSound: { value: 0 },
  uBorn: { value: 0 }, uKept: { value: 0 }, uPlan: { value: new Vector2() }, uBands: { value: new Float32Array(BANDS) },
  uPast: { value: Array.from({ length: PAST }, () => new Vector4()) },
  uTrace: { value: Array.from({ length: TRACES }, () => new Vector3(NOBODY - 1, 0, 0)) },
  uSeat: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector4(0, 9, 0, 0)) },
  uSeatLook: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector4()) },
  uSeatRun: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector2()) },
  uRoot: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector3()) },
})

/**
 * The core: a mind seen from outside. In the middle a heart, two fine shells that turn against each other. From
 * it leave a few strong nerves to the great knots, and around them stands the net itself, where a word goes on
 * from thread to thread by its real distance. The gold lights are memories, one for each that the user keeps.
 */
export class Synapse {
  /** It is born once in a window. Whoever comes back from another page finds it as it was. */
  private static alive = false

  private readonly scene = new Scene()
  private readonly camera = new PerspectiveCamera(30, 1, 0.1, 40)
  private readonly lens: Lens
  private readonly told = signals()
  private readonly net = new Group()
  private readonly shells: readonly [Group, Group]
  private readonly nucleus: Mesh<SphereGeometry, ShaderMaterial>
  private readonly small: boolean

  private readonly pose = { ...POSES.idle }
  private phase: Phase = 'idle'
  private turning = 0
  private push = 0
  private wave = 0
  private tick = 0
  private looked = { x: 0, y: 0 }
  private readonly thoughts = [0, 0, 0]
  private kept = NOBODY

  constructor(preset: Preset) {
    const { nodes, dust, samples } = PRESETS[preset]
    this.small = preset === 'small'
    if (Synapse.alive) this.told.uBorn.value = 1
    this.lens = new Lens(samples, this.small)
    const wide = this.small ? 2.3 : 1
    const look = { common: COMMON, uniforms: this.told }
    const inNet = { ...look, place: PLACE, shade: SHADE }
    const { nodes: places, threads, curves, trails } = weave(nodes)
    const next = chance(5)

    this.scene.add(this.air())
    this.net.add(
      strands(threads.map(({ from, to, seed, leads }): Strand => {
        const [a, b] = [places[from]!, places[to]!]
        // Threads of the heart begin at its shell, not in its middle.
        const far = Math.hypot(...b.at)
        const start = from === 0 ? ([b.at[0] / far * HEART, b.at[1] / far * HEART, b.at[2] / far * HEART] as const) : a.at
        return { from: start, to: b.at, a: a.hops, b: b.hops, k: [seed, 0, Number(leads), from === 0 ? 0.8 : 0.85 + Math.min(1, Math.max(a.rank, b.rank)) * 0.55] }
      }), { ...inNet, look: THREAD, size: 0.0033 * wide, blur: this.small ? 0 : 0.0052 }),
      strands(curves.map(({ from, to, start, end, t, seed, kind }): Strand => {
        const thick = kind === 'nerve' ? 1 + seed * 0.7 : kind === 'bridge' ? 0.55 + seed * 0.25 : (0.75 + seed * 0.4) * (1 - t[0] * 0.6)
        return { from, to, a: [start, t[0], 0, 0], b: [end, t[1], 0, 0], k: [seed, GROUP[kind], 0, thick] }
      }), { ...inNet, look: NERVE, size: 0.0052 * wide, blur: this.small ? 0 : 0.005 }),
      lights(places.slice(1).map(({ at, hops, seed, rank, memory }): Light => {
        const size = memory >= 0 ? 0.0105 : rank > 1 ? 0.0165 + seed * 0.006 : rank > 0 ? 0.0085 + rank * 0.009 : 0.0034 + seed * 0.0036
        return { at, d: hops, k: [seed, memory, Math.min(1.4, rank), size] }
      }), { ...inNet, look: NODE, size: this.small ? 2 : 1, blur: this.small ? 0 : 0.0068 }),
      lights(places.filter(({ rank }) => rank > 1).map(({ at, seed }): Light => ({ at, d: [Math.hypot(...at), 0, 0, 0], k: [seed, 0, 0, 0.085 + seed * 0.05] })), { ...inNet, look: AIR, size: 1, haze: true }),
    )
    if (trails.length)
      this.net.add(strands(trails.flatMap((trail, memory) => trail.slice(1).map((to, index): Strand => {
        const from = index === 0 ? places[to]!.at.map((value) => value * (HEART / Math.hypot(...places[to]!.at))) as unknown as Strand['from'] : places[trail[index]!]!.at
        return { from, to: places[to]!.at, a: [index / (trail.length - 1), 0, 0, 0], b: [(index + 1) / (trail.length - 1), 0, 0, 0], k: [0, memory, 0, 1] }
      })), { ...inNet, look: TRAIL, size: 0.0052 }))

    this.shells = [this.shell(this.small ? 60 : 120, 0.175, this.small ? 0.14 : 0.095, 1), this.shell(this.small ? 32 : 80, 0.285, this.small ? 0.3 : 0.19, 1.1)]
    this.nucleus = new Mesh(new SphereGeometry(0.066, 40, 28), new ShaderMaterial({
      uniforms: this.told,
      vertexShader: /* glsl */ `${COMMON} varying vec3 vWay, vAt;
        void main() { vec3 way = normalize(position); vWay = mat3(modelMatrix) * way; vec4 at = modelMatrix * vec4(position * (1.0 + drift(way).x * 0.18), 1.0); vAt = at.xyz; gl_Position = projectionMatrix * viewMatrix * at; }`,
      fragmentShader: /* glsl */ `${COMMON} varying vec3 vWay, vAt;
        void main() { float front = clamp(dot(normalize(vWay), normalize(cameraPosition - vAt)), 0.0, 1.0); gl_FragColor = vec4(mood(mix(vec3(0.34, 0.32, 1.0) * 1.1, vec3(0.92, 0.90, 1.0) * 2.0, front * front)) * (0.40 + uEnergy * 0.62 + uSound * 0.9 + uKick * 0.7), 1.0); }`,
    }))
    const heart = new Group().add(...this.shells, this.nucleus)
    heart.scale.setScalar(this.small ? 1.45 : 1)
    this.scene.add(this.net, heart, this.dial(), ...this.plan())

    if (dust)
      this.scene.add(lights(Array.from({ length: dust }, (): Light => {
        const belt = next() < 0.62
        const flat = (next() + next() + next() + next() - 2) / 1.15
        return { at: [next() * Math.PI * 2, belt ? 1.55 + next() ** 1.6 * 1.5 : 1.4 + next() * 3.2, flat * (belt ? 0.07 : 1.5)], d: [0, 0, 0, 0], k: [next(), Number(belt), 0, 0.0019 + next() ** 5 * 0.0036] }
      }), { ...look, place: DUST_PLACE, shade: DUST_SHADE, look: DUST, size: 1, blur: 0.0016 }))
  }

  /** The dark around the core, lit from its middle, and the thin flare that a lens gives a strong light. */
  private air(): Mesh {
    const sheet = new Mesh(new PlaneGeometry(2, 2), new ShaderMaterial({
      uniforms: this.told, depthTest: false, depthWrite: false,
      vertexShader: 'varying vec2 vPlace; void main() { vPlace = position.xy; gl_Position = vec4(position.xy, 0.9999, 1.0); }',
      fragmentShader: /* glsl */ `${COMMON} uniform float uSpan; varying vec2 vPlace;
        void main() {
          vec2 p = vPlace * vec2(uSize.x / uSize.y, 1.0) * uSpan, q = turn(0.6 + uTime * 0.012) * p; float r = length(p);
          float cloud = 0.5 + 0.25 * sin(q.x * 1.7 + sin(q.y * 1.3 + uTime * 0.05) * 1.6) + 0.25 * sin(q.y * 2.1 - sin(q.x * 1.9 - uTime * 0.04) * 1.4);
          float heart = 0.06 + uEnergy * 0.10 + uSound * 0.30 + uKick * 0.2;
          vec2 rim = smoothstep(vec2(1.0), vec2(0.35), abs(vPlace));
          vec3 c = mood(vec3(0.010, 0.0145, 0.098)) * exp(-r * r * 0.62) * (0.62 + cloud * 0.45) * (0.45 + uEnergy * 0.75 + uSound * 0.4);
          c += mood(vec3(0.42, 0.40, 1.0)) * (exp(-r * r * 16.0) * 0.42 + exp(-r * 3.4) * 0.26) * heart;
          c += mood(vec3(0.30, 0.36, 1.0)) * exp(-p.y * p.y * 3400.0) * exp(-abs(p.x) * 1.7) * heart * 0.95;
          gl_FragColor = vec4(c * rim.x * rim.y, 1.0);
        }`,
    }))
    sheet.frustumCulled = false
    sheet.renderOrder = -1
    return sheet
  }

  private shell(count: number, radius: number, far: number, wide: number): Group {
    const points = Array.from({ length: count }, (_, index) => around(index, count).map((value) => value * radius) as unknown as Strand['from'])
    const next = chance(count)
    const none = [0, 0, 0, 0] as const
    const look = { common: COMMON, uniforms: this.told, place: SHELL_PLACE, shade: SHELL_SHADE }
    return new Group().add(
      strands(join(points, () => 5, far).map(([from, to]) => ({ from: points[from]!, to: points[to]!, a: none, b: none, k: [next(), 0, 0, wide] })), { ...look, look: SHELL_LINE, size: this.small ? 0.007 : 0.003 }),
      lights(points.map((at) => ({ at, d: none, k: [next(), 0, 0, 0.004 + next() * 0.003] })), { ...look, look: SHELL_DOT, size: this.small ? 1.8 : 1 }),
    )
  }

  /** The nerve of every step, and the light it ends in. */
  private plan(): [Mesh, Points] {
    const look = { common: COMMON, uniforms: this.told, place: PLAN_PLACE, shade: PLAN_SHADE }
    const slots = Array.from({ length: MAX_SATELLITES }, (_, index) => index)
    const pieces = 30
    return [
      strands(slots.flatMap((slot) => Array.from({ length: pieces }, (_, index): Strand => ({
        from: [index / pieces, 0, 0], to: [(index + 1) / pieces, 0, 0], a: [index / pieces, 0, 0, 0], b: [(index + 1) / pieces, 0, 0, 0], k: [0, slot, 0, 1],
      }))), { ...look, look: PLAN_LINE, size: 0.0056 }),
      lights(slots.map((slot) => ({ at: [1, 0, 0], d: [0, 0, 0, 0], k: [0, slot, 0, 0.026] })), { ...look, look: PLAN_DOT, size: 1 }),
    ]
  }

  /** Around the heart: the sound that is heard or spoken as one line, and the share of the plan that is finished. */
  private dial(): Mesh {
    const sheet = new Mesh(new PlaneGeometry(1.6, 1.6), new ShaderMaterial({
      uniforms: this.told, transparent: true, depthWrite: false, depthTest: false, blending: AdditiveBlending,
      vertexShader: 'varying vec2 vPlace; void main() { vPlace = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: /* glsl */ `${COMMON} uniform vec2 uPlan; varying vec2 vPlace;
        void main() {
          float r = length(vPlace), turned = fract(atan(vPlace.x, vPlace.y) / TAU + 1.0), side = abs(turned * 2.0 - 1.0), px = fwidth(r);
          float wave = band(side) * (0.7 + 0.3 * sin(turned * TAU * 24.0 + uTime * 9.0));
          float line = smoothstep(px * 1.6 + 0.0012, 0.0, abs(r - 0.415 - wave * 0.17)), under = smoothstep(px * 1.6 + 0.0008, 0.0, abs(r - 0.415 + wave * 0.05));
          vec3 c = mood(LILAC + 0.3) * (line * 0.75 + under * 0.22) * smoothstep(0.02, 0.25, uSound);
          float ring = smoothstep(px + 0.0030, px * 0.5, abs(r - 0.365)), lit = step(turned, uPlan.x), head = exp(-pow((turned - uPlan.x) * 60.0, 2.0)) * step(0.001, uPlan.x) * step(uPlan.x, 0.999);
          c += mood(CYAN) * ring * (0.10 + lit * 0.9 + head * 1.6) * uPlan.y;
          gl_FragColor = vec4(c, 1.0);
        }`,
    }))
    sheet.visible = !this.small
    return sheet
  }

  /** One wave through the net, as when somebody touches it. */
  tap(): void {
    this.wave = 1
    this.told.uKick.value = 1
  }

  /** Turns the core by hand. It runs on for a while. */
  turn(by: number): void {
    this.push += by
  }

  /** Lights the way to one memory. */
  recall(memory: number): void {
    const free = this.told.uTrace.value.reduce((best, trace) => (trace.z < best.z ? trace : best))
    free.set(memory, 0, 1)
  }

  /** True while something moves that is not in the pose of the phase: then a resting core is drawn at full pace. */
  get stirred(): boolean {
    return this.told.uKick.value > 0.02 || this.told.uSound.value > 0.02 || this.told.uBorn.value < 1 || Math.abs(this.push) > 0.01 || this.told.uTrace.value.some(({ z }) => z > 0.02)
  }

  step(lag: number, { phase, around: steps, done, kept, still, heard, said, hand }: Told): void {
    const now = this.told
    const step = Math.min(lag, 0.1)
    const moving = still ? 0 : step
    const damp = (from: number, to: number, rate: number): number => MathUtils.damp(from, to, rate, step)

    if (phase !== this.phase) {
      // Called from rest: one wave, so the eye sees that it woke. And one when all is done.
      if (phase === 'completed' || (phase === 'listening' && RESTING.has(this.phase))) this.wave = 1
      if (phase === 'listening' && RESTING.has(this.phase) && !still) now.uKick.value = 1
      this.phase = phase
    }
    const goal = POSES[phase]
    for (const key of ['stand', 'comb', 'flow', 'energy', 'scan'] as const) this.pose[key] = damp(this.pose[key], goal[key], still ? 12 : 3.2)
    now.uKick.value = damp(now.uKick.value, 0, 2.4)
    this.push = damp(this.push, 0, 1.8)
    now.uTime.value += moving
    now.uFlow.value += (this.pose.flow + now.uKick.value * 1.5) * moving
    this.turning += moving * (0.05 + this.pose.flow * 0.09) + this.push * step * 4
    now.uBorn.value = still ? 1 : Math.min(1, now.uBorn.value + step / 2.8)
    Synapse.alive ||= now.uBorn.value === 1

    // Sound: fast up, slow down, like the needle of a meter.
    let sum = 0
    let spoken = 0
    for (let band = 0; band < BANDS; band += 1) {
      const loud = Math.max(heard[band] ?? 0, said[band] ?? 0)
      const shown = now.uBands.value[band] ?? 0
      sum += now.uBands.value[band] = damp(shown, loud, loud > shown ? 28 : 8)
      spoken += said[band] ?? 0
    }
    const sound = Math.min(1, (sum / BANDS) * 2.4)
    const speaks = spoken / BANDS > 0.02
    now.uSound.value = damp(now.uSound.value, sound, 14)
    now.uWake.value = damp(now.uWake.value, phase === 'listening' && !speaks ? 1 : 0, 4)
    now.uWay.value = damp(now.uWay.value, speaks || GIVING.has(phase) ? 1 : -1, 5)
    now.uRun.value += moving * now.uWay.value * (0.22 + this.pose.flow * 0.55 + now.uSound.value * 0.5 + now.uKick.value * 0.6)
    this.remember(moving, steps.filter(({ state }) => state === 'running' || state === 'verifying').length)

    now.uEnergy.value = this.pose.energy + now.uSound.value * 0.3
    now.uComb.value = this.pose.comb
    now.uTwist.value = this.pose.comb * (1 - now.uPlan.value.y * 0.75)
    now.uSwell.value = this.pose.stand + (still ? 0 : Math.sin(now.uTime.value * 0.9) * 0.02)
    now.uScan.value = this.pose.scan
    now.uScanAt.value = Math.sin(now.uTime.value * 1.5) * 1.25
    now.uFail.value = damp(now.uFail.value, phase === 'failed' ? 1 : 0, 3)
    const tone = TONES.get(phase)
    if (tone) {
      const ease = 1 - Math.exp(-6 * step)
      now.uMood.value.x += (tone.r - now.uMood.value.x) * ease
      now.uMood.value.y += (tone.g - now.uMood.value.y) * ease
      now.uMood.value.z += (tone.b - now.uMood.value.z) * ease
    }
    now.uMood.value.w = damp(now.uMood.value.w, tone ? 1 : 0, 3.5)

    this.seats(steps, done, damp)
    this.memories(kept, moving, still)

    const over = hand.over && !still
    this.looked.x = damp(this.looked.x, over ? hand.x : 0, 3)
    this.looked.y = damp(this.looked.y, over ? hand.y : 0, 3)
    now.uHand.value.set(hand.x * now.uSpan.value * (now.uSize.value.x / now.uSize.value.y), hand.y * now.uSpan.value, damp(now.uHand.value.z, over ? 1 : 0, 5))
    this.net.rotation.set(0.16 - this.looked.y * 0.3, this.turning * 1.4 + this.looked.x * 0.5, 0.08)
    const spin = now.uTime.value * 0.22 + now.uFlow.value * 0.9
    this.shells[0].rotation.set(spin * 0.4, -spin, 0.3)
    this.shells[1].rotation.set(-spin * 0.55, spin * 0.6, -0.5)
    this.nucleus.scale.setScalar(1 + now.uSound.value * 0.45 + now.uKick.value * 0.4)
    // Called, it comes closer. That alone says that it listens, before any light does.
    const closer = now.uWake.value * 0.28 + now.uKick.value * 0.18 - this.pose.comb * 0.12 - (1 - now.uBorn.value) ** 2 * 1.6
    this.camera.position.set(this.looked.x * 0.25, this.looked.y * 0.18, AWAY - closer)
    this.camera.lookAt(0, 0, 0)
  }

  /** Sound and thought leave a trail in time, and the shaders let that trail run along the net. */
  private remember(moving: number, busy: number): void {
    const past = this.told.uPast.value
    for (this.tick += moving; this.tick > TICK; this.tick -= TICK) {
      const often = (0.18 + this.pose.comb * 2.6 + busy * 1.2) * TICK * (1 - this.told.uFail.value)
      this.thoughts.forEach((thought, index) => {
        this.thoughts[index] = (Math.random() < often ? 1 : thought) * 0.8
      })
      past.unshift(past.pop()!.set(Math.min(1.4, this.told.uSound.value + this.wave), this.thoughts[0]!, this.thoughts[1]!, this.thoughts[2]!))
      this.wave *= 0.86
    }
  }

  private seats(steps: readonly Satellite[], done: number, damp: (from: number, to: number, rate: number) => number): void {
    const { uSeat, uSeatLook, uSeatRun, uRoot, uPlan } = this.told
    uPlan.value.set(damp(uPlan.value.x, done, 4), damp(uPlan.value.y, steps.length ? 1 : 0, 4))
    for (let index = 0; index < MAX_SATELLITES; index += 1) {
      const at = uSeat.value[index]!
      const look = uSeatLook.value[index]!
      const run = uSeatRun.value[index]!
      const satellite = steps[index]
      const state = satellite?.state ?? 'pending'
      const fresh = at.w < 0.02
      at.w = damp(at.w, satellite ? 1 : 0, 5)
      look.w = damp(look.w, satellite ? LOOKS[state].pull : 0, 5)
      run.set(damp(run.x, state === 'running' || state === 'verifying' || state === 'waiting' ? 1 : 0, 6), damp(run.y, state === 'done' || state === 'already' ? 1 : 0, 5))
      if (!satellite) continue
      const colour = LIGHTS[state]
      const [x, y, z] = seat(satellite, steps.length)
      // A plan can grow while it runs. The steps that are there then make room.
      at.set(fresh ? x : damp(at.x, x, 4), fresh ? y : damp(at.y, y, 4), z, at.w)
      look.set(fresh ? colour.r : damp(look.x, colour.r, 6), fresh ? colour.g : damp(look.y, colour.g, 6), fresh ? colour.b : damp(look.z, colour.b, 6), look.w)
      const need = satellite.needs.at(-1)
      const root = need === undefined ? undefined : uSeat.value[need]
      if (root && need !== index) uRoot.value[index]!.set(root.x, root.y, root.z)
      else uRoot.value[index]!.set(0, 0, 0)
    }
  }

  /** A new memory leaves the heart as a spark, and its light goes on when the spark arrives. */
  private memories(kept: number, moving: number, still: boolean): void {
    const { uKept, uTrace } = this.told
    // Many at once is a list that was read, not something that was just said.
    if (kept === this.kept + 1 && kept > 1 && !still) this.recall(kept - 1)
    else if (kept !== this.kept) uKept.value = kept
    this.kept = kept
    for (const trace of uTrace.value) {
      if (trace.z <= 0) continue
      trace.y += moving * 1.05
      if (trace.y >= 1) uKept.value = Math.max(uKept.value, Math.min(kept, trace.x + 1))
      if (trace.y > 1.7) trace.z = Math.max(0, trace.z - moving * 2.5)
    }
  }

  /** `width` and `height` are real pixels. `fit` is the share of the shorter side that the core may fill. */
  draw(gl: WebGLRenderer, width: number, height: number, fit = 1): void {
    const span = (EXTENT / fit) * (height / Math.min(width, height))
    this.camera.aspect = width / height
    this.camera.fov = MathUtils.radToDeg(2 * Math.atan(span / AWAY))
    this.camera.updateProjectionMatrix()
    this.told.uSpan.value = span
    this.told.uSize.value.set(width, height)
    this.told.uPixel.value = (height / 2) * (AWAY / span)
    this.lens.draw(gl, this.scene, this.camera, width, height)
  }

  /** Where a step stands in the picture, from 0 to 1 on both sides, and how much of it is there. */
  mark(index: number, into: Vector3): number {
    const at = this.told.uSeat.value[index]!
    into.set(at.x, at.y, at.z).project(this.camera)
    into.set((into.x + 1) / 2, (1 - into.y) / 2, 0)
    return at.w
  }

  dispose(): void {
    this.scene.traverse((thing) => {
      if (!(thing instanceof Mesh || thing instanceof Points)) return
      ;(thing.geometry as { dispose(): void }).dispose()
      ;(thing.material as ShaderMaterial).dispose()
    })
    this.lens.dispose()
  }
}
