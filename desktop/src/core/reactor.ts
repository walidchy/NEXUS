import {
  BufferAttribute, BufferGeometry, Color, CustomBlending, DoubleSide, Mesh, OneFactor, PlaneGeometry, Points, RingGeometry, ShaderMaterial,
  SphereGeometry, Vector3, Vector4,
} from 'three'
import { BANDS } from '@/lib/levels'
import { MAX_SATELLITES } from './pose'

/**
 * The core is a small sun inside a cloud of sparks. Everything is drawn by the graphics card from a
 * handful of numbers, so the processor only sets those numbers: five draw calls, no post-processing.
 */

const LAST = BANDS - 1
/** Light is added to whatever is behind the window, so a dark pixel stays see-through. */
const LIGHT = 'gl_FragColor.a = clamp(max(gl_FragColor.r, max(gl_FragColor.g, gl_FragColor.b)), 0.0, 1.0);'

/** Sparks spread evenly over a sphere, the same on every start. */
export function sparkGeometry(count: number): BufferGeometry {
  const geometry = new BufferGeometry()
  const place = new Float32Array(count * 3)
  const seed = new Float32Array(count)
  const golden = Math.PI * (3 - Math.sqrt(5))
  const chance = (index: number, salt: number): number => Math.abs((Math.sin(index * 127.1 + salt * 311.7) * 43758.5453) % 1)
  const spacing = Math.sqrt((4 * Math.PI) / count)
  for (let index = 0; index < count; index += 1) {
    const y = Math.max(-1, Math.min(1, 1 - (2 * (index + 0.5)) / count + (chance(index, 1) - 0.5) * spacing))
    const turn = index * golden + (chance(index, 2) - 0.5) * spacing
    const ring = Math.sqrt(1 - y * y)
    place.set([Math.cos(turn) * ring, y, Math.sin(turn) * ring], index * 3)
    seed[index] = chance(index, 3)
  }
  geometry.setAttribute('position', new BufferAttribute(place, 3))
  geometry.setAttribute('seed', new BufferAttribute(seed, 1))
  return geometry
}

const sparkVertex = /* glsl */ `
  uniform float uFlow, uTurn, uSwell, uOrder, uSize, uPixel, uScan, uScanAt, uRipple, uSaid, uTouched;
  uniform float uHeard[${BANDS}];
  uniform vec3 uPoles[${MAX_SATELLITES}];
  uniform vec4 uTints[${MAX_SATELLITES}];
  uniform vec3 uTouch;
  attribute float seed;
  varying vec3 vTint;
  varying float vGlow, vFade;

  void main() {
    float t = uFlow;
    // Three shells, turning against each other.
    float layer = floor(seed * 3.0);
    float way = layer == 1.0 ? -1.0 : 1.0;
    float spin = uTurn * (1.0 + layer * 0.4) * way;
    vec3 place = vec3(position.x * cos(spin) + position.z * sin(spin), position.y, position.z * cos(spin) - position.x * sin(spin));

    // At rest the sparks wander. While NEXUS thinks they fall into lanes that run against each other.
    vec3 wander = vec3(
      sin(place.y * 3.1 + t * 1.3 + seed * 6.3),
      sin(place.z * 2.7 + t * 1.1 + seed * 4.1),
      sin(place.x * 2.9 - t * 0.9 + seed * 9.2));
    float latitude = asin(clamp(place.y, -1.0, 1.0));
    float lane = floor((latitude / 3.14159265 + 0.5) * 11.0);
    float snapped = ((lane + 0.5) / 11.0 - 0.5) * 3.14159265;
    float along = atan(place.z, place.x) + t * 0.8 * uOrder * (mod(lane, 2.0) < 0.5 ? 1.0 : -1.0);
    float held = mix(latitude, snapped, uOrder * (0.82 + seed * 0.18));
    vec3 ordered = vec3(cos(held) * cos(along), sin(held), cos(held) * sin(along));
    vec3 out_ = normalize(ordered + wander * 0.17 * (1.0 - uOrder * 0.9));

    // The microphone lifts one band of latitude for each band of pitch.
    float slot = clamp(abs(out_.y) * ${BANDS}.0, 0.0, ${LAST}.0);
    float heard = mix(uHeard[int(slot)], uHeard[int(min(slot + 1.0, ${LAST}.0))], fract(slot));

    float radius = 1.0 + (layer - 1.0) * 0.05 + uSwell * 0.3 + sin(t * 1.7 + seed * 40.0) * 0.014;
    radius += heard * 0.34 * (0.45 + seed);

    // The voice of NEXUS leaves the front as rings, a finished plan as a single one from the top.
    float front = acos(clamp(out_.z, -1.0, 1.0));
    float wave = sin(front * 9.0 - t * 3.2 - uSaid * 2.0) * uSaid * exp(-front * 0.8);
    radius += wave * 0.17;
    float falling = 1.0 - smoothstep(0.0, 0.34, abs((1.0 - out_.y) * 0.5 - uRipple * 1.3 + 0.15));
    falling *= step(0.001, uRipple) * (1.0 - uRipple);
    radius += falling * 0.24;

    // Each step of a plan pulls the sparks nearest to it, and lends them its colour.
    vec3 tint = vec3(0.0);
    float tinted = 0.0;
    for (int index = 0; index < ${MAX_SATELLITES}; index += 1) {
      float strength = uTints[index].w;
      if (strength < 0.01) continue;
      float near = pow(max(dot(out_, normalize(uPoles[index])), 0.0), 7.0) * strength;
      tint += uTints[index].rgb * near;
      tinted += near;
      radius += near * 0.32;
    }

    // And so does the pointer.
    float touch = pow(max(dot(out_, uTouch), 0.0), 12.0) * uTouched;
    radius += touch * 0.2;

    float pulse = uOrder * smoothstep(0.7, 1.0, sin(along * 2.0 + t * 2.6 + lane * 1.7));
    float scanning = uScan * (1.0 - smoothstep(0.0, 0.16, abs(out_.y - uScanAt)));
    vGlow = heard * 0.9 + pulse * 0.6 + scanning * 1.3 + falling * 1.1 + max(wave, 0.0) * 1.4 + tinted * 0.8 + touch * 1.1;
    vTint = tinted > 0.001 ? tint / tinted * clamp(tinted * 1.6, 0.0, 1.0) : vec3(0.0);

    vec4 world = modelMatrix * vec4(out_ * radius, 1.0);
    vec4 seen = viewMatrix * world;
    // Sparks on the far side are dimmer, which is what gives the cloud its depth.
    vFade = smoothstep(-1.3, 0.8, dot(normalize(world.xyz), normalize(cameraPosition)));
    gl_Position = projectionMatrix * seen;
    gl_PointSize = max(1.0, uSize * uPixel * (0.55 + seed * 0.9) * (1.0 + min(vGlow, 1.5) * 0.7) / -seen.z);
  }
`

const sparkFragment = /* glsl */ `
  uniform vec3 uHot, uCool;
  uniform float uEnergy;
  varying vec3 vTint;
  varying float vGlow, vFade;

  void main() {
    float away = length(gl_PointCoord - 0.5) * 2.0;
    float soft = (1.0 - smoothstep(0.0, 1.0, away));
    vec3 own = mix(mix(uCool, uHot, clamp(0.25 + vGlow, 0.0, 1.0)), vTint, clamp(length(vTint) * 1.2, 0.0, 1.0));
    gl_FragColor = vec4(own * soft * soft * (0.38 + vGlow * 0.9) * (0.3 + uEnergy) * (0.2 + vFade * 0.8), 1.0);
    #include <colorspace_fragment>
    ${LIGHT}
  }
`

const facing = /* glsl */ `varying vec2 vAt; void main() { vAt = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`

/** The small sun in the middle: brightest where it faces you, with slow weather on it. */
const heartShader = {
  vertexShader: /* glsl */ `
    uniform float uFlow, uSaid;
    varying vec3 vNormal, vPoint, vHome;
    void main() {
      vHome = position;
      float skin = sin(position.x * 9.0 + uFlow * 2.1) * sin(position.y * 8.0 - uFlow * 1.7) * sin(position.z * 7.0 + uFlow * 1.3);
      vec3 point = position * (1.0 + uSaid * 0.22 + skin * (0.025 + uSaid * 0.05));
      vNormal = normalize(mat3(modelMatrix) * normal);
      vec4 world = modelMatrix * vec4(point, 1.0);
      vPoint = world.xyz;
      gl_Position = projectionMatrix * viewMatrix * world;
    }`,
  fragmentShader: /* glsl */ `
    uniform vec3 uHot, uCool;
    uniform float uFlow, uEnergy, uSaid;
    varying vec3 vNormal, vPoint, vHome;
    void main() {
      float towards = max(dot(normalize(vNormal), normalize(cameraPosition - vPoint)), 0.0);
      vec3 p = vHome * 6.0;
      float weather = sin(p.x + uFlow * 1.4 + sin(p.y * 1.7 - uFlow)) * sin(p.y * 1.3 - uFlow * 1.1 + sin(p.z * 1.5 + uFlow * 0.7)) * 0.5 + 0.5;
      float power = 0.3 + uEnergy * 0.7 + uSaid * 0.6;
      float veins = smoothstep(0.35, 0.9, weather);
      vec3 colour = uCool * 0.12 + mix(uCool, uHot, veins) * (0.12 + veins * 0.75) * power;
      colour += vec3(1.0) * veins * pow(towards, 2.0) * 0.35 * power;
      colour += uHot * pow(1.0 - towards, 2.2) * 1.1 * power;
      gl_FragColor = vec4(colour, 1.0);
      #include <colorspace_fragment>
    }`,
}

/** Light around the sun, painted on one square instead of blurring the whole picture. */
const glowShader = {
  vertexShader: facing,
  fragmentShader: /* glsl */ `
    uniform vec3 uHot;
    uniform float uPower;
    varying vec2 vAt;
    void main() {
      float away = length(vAt) / 1.9;
      float light = exp(-away * away * 26.0) * 0.5 + exp(-away * 5.5) * 0.16;
      light *= (1.0 - smoothstep(0.6, 1.0, away));
      gl_FragColor = vec4(uHot * light * uPower, 1.0);
      #include <colorspace_fragment>
      ${LIGHT}
    }`,
}

/** A dial of bars between the sun and the cloud: the sound, as it is heard or spoken. */
const dialShader = {
  vertexShader: facing,
  fragmentShader: /* glsl */ `
    uniform vec3 uHot;
    uniform float uShown;
    uniform float uLevel[${BANDS}];
    varying vec2 vAt;
    void main() {
      float away = length(vAt);
      float turn = fract(atan(vAt.x, -vAt.y) / 6.2831853 + 1.0);
      // The same on the left and on the right, low voices at the bottom.
      float half_ = abs(turn * 2.0 - 1.0) * 30.0;
      float bar = floor(half_);
      float level = uLevel[int(min(bar / 30.0 * ${BANDS}.0, ${LAST}.0))];
      float inside = smoothstep(0.14, 0.24, fract(half_)) * (1.0 - smoothstep(0.76, 0.86, fract(half_)));
      float reach = 0.58 + 0.018 + level * 0.3;
      float body = step(0.58, away) * (1.0 - smoothstep(reach - 0.006, reach, away));
      gl_FragColor = vec4(uHot * inside * body * (0.16 + level * 1.1) * uShown, 1.0);
      #include <colorspace_fragment>
      ${LIGHT}
    }`,
}

/** A broken ring, as on an instrument. */
const arcShader = {
  vertexShader: facing,
  fragmentShader: /* glsl */ `
    uniform vec3 uHot;
    uniform float uCuts, uFill, uShown;
    varying vec2 vAt;
    void main() {
      float turn = fract(atan(vAt.x, vAt.y) / 6.2831853 + 1.0);
      float piece = fract(turn * uCuts);
      float lit = smoothstep(0.0, 0.02, piece) * (1.0 - smoothstep(uFill - 0.02, uFill, piece));
      float head = smoothstep(uFill - 0.12, uFill, piece) * lit;
      gl_FragColor = vec4(uHot * lit * (0.5 + head * 0.9) * uShown, 1.0);
      #include <colorspace_fragment>
      ${LIGHT}
    }`,
}

const additive = {
  transparent: true, depthWrite: false, blending: CustomBlending, blendSrc: OneFactor, blendDst: OneFactor, blendSrcAlpha: OneFactor, blendDstAlpha: OneFactor,
} as const

/** Three rings, each with its own radius, cuts, lean and pace. */
const ARCS = [
  { radius: 1.19, cuts: 3, fill: 0.72, lean: [0.42, 0.12], pace: 0.5 },
  { radius: 1.27, cuts: 5, fill: 0.46, lean: [-0.2, -0.38], pace: -0.34 },
  { radius: 1.34, cuts: 2, fill: 0.3, lean: [0.16, 0.34], pace: 0.22 },
] as const

export function reactor(count: number) {
  const hot = { value: new Color() }
  const cool = { value: new Color() }
  const sparks = new ShaderMaterial({
    ...additive,
    vertexShader: sparkVertex,
    fragmentShader: sparkFragment,
    uniforms: {
      uFlow: { value: 0 }, uTurn: { value: 0 }, uSwell: { value: 0 }, uOrder: { value: 0 }, uEnergy: { value: 0 },
      // Fewer sparks are drawn larger, so the cloud keeps its weight.
      uSize: { value: 0.024 * (7000 / count) ** 0.3 }, uPixel: { value: 1 },
      uScan: { value: 0 }, uScanAt: { value: 0 }, uRipple: { value: 0 }, uSaid: { value: 0 },
      uTouch: { value: new Vector3(0, 0, 1) }, uTouched: { value: 0 },
      uHeard: { value: new Float32Array(BANDS) },
      uPoles: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector3(0, 0, 2)) },
      uTints: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector4(0, 0, 0, 0)) },
      uHot: hot, uCool: cool,
    },
  })
  const heart = new ShaderMaterial({
    ...heartShader,
    uniforms: { uFlow: { value: 0 }, uEnergy: { value: 0 }, uSaid: { value: 0 }, uHot: hot, uCool: cool },
  })
  const glow = new ShaderMaterial({ ...additive, ...glowShader, depthTest: false, uniforms: { uHot: hot, uPower: { value: 0 } } })
  const dial = new ShaderMaterial({
    ...additive,
    ...dialShader,
    uniforms: { uHot: hot, uShown: { value: 1 }, uLevel: { value: new Float32Array(BANDS) } },
  })
  const cloud = new Points(sparkGeometry(count), sparks)
  cloud.frustumCulled = false
  const arcs = ARCS.map(({ radius, cuts, fill, lean, pace }) => {
    const material = new ShaderMaterial({
      ...additive,
      ...arcShader,
      side: DoubleSide,
      uniforms: { uHot: hot, uCuts: { value: cuts }, uFill: { value: fill }, uShown: { value: 0 } },
    })
    return { mesh: new Mesh(new RingGeometry(radius, radius + 0.014, 160), material), lean, pace }
  })
  const glowMesh = new Mesh(new PlaneGeometry(3.8, 3.8), glow)
  glowMesh.renderOrder = -1
  return {
    hot: hot.value,
    cool: cool.value,
    cloud,
    heart: new Mesh(new SphereGeometry(0.34, 48, 32), heart),
    glow: glowMesh,
    dial: new Mesh(new PlaneGeometry(1.9, 1.9), dial),
    arcs,
  }
}

export type Reactor = ReturnType<typeof reactor>
