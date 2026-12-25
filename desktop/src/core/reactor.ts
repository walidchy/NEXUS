import {
  BufferAttribute, BufferGeometry, Color, CustomBlending, LineSegments, Mesh, OneFactor, PlaneGeometry, Points, ShaderMaterial, SphereGeometry,
  Vector3, Vector4,
} from 'three'
import { BANDS } from '@/lib/levels'
import { MAX_SATELLITES } from './pose'
import { along, weave } from './web'

/**
 * The core is a small sun inside a web of nerves and a cloud of sparks. Everything is drawn by the graphics
 * card from a handful of numbers, so the processor only sets those numbers: six draw calls, no
 * post-processing.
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
    gl_FragColor = vec4(own * soft * soft * (0.26 + vGlow * 0.9) * (0.3 + uEnergy) * (0.2 + vFade * 0.8), 1.0);
    #include <colorspace_fragment>
    ${LIGHT}
  }
`

/** Where a point of the web is right now. It breathes, turns and answers to sound as the sparks do. */
const webPlace = /* glsl */ `
  uniform float uFlow, uTurn, uSwell, uRipple, uSaid;
  uniform float uHeard[${BANDS}];

  vec3 webPlace(vec3 home, out float heard, out float falling) {
    // Slower than the sparks, so the two slide over each other.
    float spin = uTurn * 0.6;
    vec3 place = vec3(home.x * cos(spin) + home.z * sin(spin), home.y, home.z * cos(spin) - home.x * sin(spin));
    float reach = length(place);
    vec3 out_ = place / reach;
    vec3 wander = vec3(sin(out_.y * 4.1 + uFlow * 0.9), sin(out_.z * 3.7 + uFlow * 0.7), sin(out_.x * 3.9 - uFlow * 0.8));
    out_ = normalize(out_ + wander * 0.035);
    // Only the wide shell swells and is lifted by a voice. What is near the sun stays near it.
    float wide = smoothstep(0.45, 1.0, reach);
    float slot = clamp(abs(out_.y) * ${BANDS}.0, 0.0, ${LAST}.0);
    heard = mix(uHeard[int(slot)], uHeard[int(min(slot + 1.0, ${LAST}.0))], fract(slot));
    float radius = reach * (1.0 + uSwell * 0.3 * wide + heard * 0.16 * wide);
    float front = acos(clamp(out_.z, -1.0, 1.0));
    radius += sin(front * 9.0 - uFlow * 3.2 - uSaid * 2.0) * uSaid * exp(-front * 0.8) * 0.12 * reach;
    falling = 1.0 - smoothstep(0.0, 0.34, abs((1.0 - out_.y) * 0.5 - uRipple * 1.3 + 0.15));
    falling *= step(0.001, uRipple) * (1.0 - uRipple);
    radius += falling * 0.2 * wide;
    return out_ * radius;
  }
`

/** A thread of the web. A signal is a short bright stretch that runs along it. */
const threadShader = {
  vertexShader: /* glsl */ `
    ${webPlace}
    attribute vec3 edge;
    varying float vAlong, vSeed, vWarm, vGlow, vFade, vThin;
    void main() {
      float heard, falling;
      vec4 world = modelMatrix * vec4(webPlace(position, heard, falling), 1.0);
      // The hull is a cage in the background of everything else.
      vThin = 1.0 - smoothstep(1.02, 1.16, length(position)) * 0.62;
      vAlong = edge.x;
      vSeed = edge.y;
      vWarm = edge.z;
      vGlow = heard * 0.9 + falling * 1.2;
      vFade = smoothstep(-1.3, 0.8, dot(normalize(world.xyz), normalize(cameraPosition)));
      gl_Position = projectionMatrix * viewMatrix * world;
    }`,
  fragmentShader: /* glsl */ `
    uniform vec3 uHot, uCool, uEmber;
    uniform float uEnergy, uRun, uSignal;
    varying float vAlong, vSeed, vWarm, vGlow, vFade, vThin;
    void main() {
      float head = fract(vSeed * 13.0 + uRun * (0.35 + vSeed * 0.5));
      float away = abs(vAlong - head);
      away = min(away, 1.0 - away);
      // At rest a few threads carry a signal. While NEXUS thinks, all of them do.
      float carries = step(fract(vSeed * 71.3), 0.22 + uSignal * 0.78);
      float signal = exp(-away * away * 160.0) * carries * (0.3 + uSignal);
      vec3 thread = mix(uCool, uEmber, vWarm) * (0.2 + uEnergy * 0.3 + vWarm * 0.25) * vThin;
      vec3 lit = mix(uHot, vec3(1.0, 0.94, 0.82), vWarm) * (signal * 1.3 + vGlow * 0.6);
      gl_FragColor = vec4((thread + lit) * (0.14 + vFade * 0.86), 1.0);
      #include <colorspace_fragment>
      ${LIGHT}
    }`,
}

/** Where threads meet. */
const nodeShader = {
  vertexShader: /* glsl */ `
    ${webPlace}
    uniform float uSize, uPixel, uSignal;
    attribute vec3 kind;
    varying float vWarm, vGlow, vFade, vLarge;
    void main() {
      float heard, falling;
      vec4 world = modelMatrix * vec4(webPlace(position, heard, falling), 1.0);
      vec4 seen = viewMatrix * world;
      vWarm = kind.x;
      vLarge = kind.z;
      // Each one flickers at its own pace, faster while signals run.
      float flicker = 0.5 + 0.5 * sin(uFlow * (1.4 + kind.y * 3.0) + kind.y * 40.0);
      vGlow = heard * 0.9 + falling * 1.2 + flicker * (0.25 + uSignal * 0.6);
      vFade = smoothstep(-1.3, 0.8, dot(normalize(world.xyz), normalize(cameraPosition)));
      gl_Position = projectionMatrix * seen;
      gl_PointSize = max(1.5, uSize * uPixel * (1.4 + kind.x * 0.5 + kind.z * 6.5 + min(vGlow, 1.5) * (0.9 + kind.z * 1.5)) / -seen.z);
    }`,
  fragmentShader: /* glsl */ `
    uniform vec3 uHot, uCool, uEmber;
    uniform float uEnergy;
    varying float vWarm, vGlow, vFade, vLarge;
    void main() {
      float away = length(gl_PointCoord - 0.5) * 2.0;
      float soft = 1.0 - smoothstep(0.0, 1.0, away);
      // A large node is a bright grain inside a wide halo.
      float grain = mix(soft * soft, exp(-away * away * 26.0) * 2.4 + soft * soft * 0.5, vLarge);
      vec3 own = mix(mix(uCool, uHot, clamp(0.3 + vGlow, 0.0, 1.0)), mix(uEmber, vec3(1.0, 0.94, 0.82), clamp(vGlow * 0.8 + vLarge * 0.25, 0.0, 1.0)), vWarm);
      gl_FragColor = vec4(own * grain * (0.5 + vGlow) * (0.35 + uEnergy) * (0.2 + vFade * 0.8), 1.0);
      #include <colorspace_fragment>
      ${LIGHT}
    }`,
}

/** The web as the graphics card wants it: every thread in short straight pieces, and every node as a point. */
export function webGeometry(count: number): { threads: BufferGeometry; nodes: BufferGeometry } {
  const web = weave(count)
  const place: number[] = []
  const edge: number[] = []
  for (const thread of web.threads) {
    for (let piece = 0; piece < thread.pieces; piece += 1) {
      for (const share of [piece / thread.pieces, (piece + 1) / thread.pieces]) {
        place.push(...along(thread, share))
        edge.push(share, thread.seed, thread.warm)
      }
    }
  }
  const threads = new BufferGeometry()
  threads.setAttribute('position', new BufferAttribute(new Float32Array(place), 3))
  threads.setAttribute('edge', new BufferAttribute(new Float32Array(edge), 3))
  const nodes = new BufferGeometry()
  nodes.setAttribute('position', new BufferAttribute(new Float32Array(web.nodes.flatMap(({ at }) => [...at])), 3))
  nodes.setAttribute('kind', new BufferAttribute(new Float32Array(web.nodes.flatMap(({ warm, seed, large }) => [warm, seed, large ? 1 : 0])), 3))
  return { threads, nodes }
}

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
    uniform vec3 uHot, uEmber;
    uniform float uFlow, uEnergy, uSaid;
    varying vec3 vNormal, vPoint, vHome;
    void main() {
      float towards = max(dot(normalize(vNormal), normalize(cameraPosition - vPoint)), 0.0);
      vec3 p = vHome * 6.0;
      float weather = sin(p.x + uFlow * 1.4 + sin(p.y * 1.7 - uFlow)) * sin(p.y * 1.3 - uFlow * 1.1 + sin(p.z * 1.5 + uFlow * 0.7)) * 0.5 + 0.5;
      float power = 0.3 + uEnergy * 0.7 + uSaid * 0.6;
      float veins = smoothstep(0.35, 0.9, weather);
      // White where it burns, the colour of the ember where it cools, and a rim that glows.
      vec3 white = vec3(1.0, 0.97, 0.9);
      vec3 colour = uEmber * 0.12 + mix(uEmber * 0.6, white, veins) * (0.1 + veins * 0.42) * power;
      colour += white * veins * pow(towards, 2.0) * 0.22 * power;
      colour += mix(uEmber, uHot, 0.3) * pow(1.0 - towards, 2.4) * 0.8 * power;
      gl_FragColor = vec4(colour, 1.0);
      #include <colorspace_fragment>
    }`,
}

/** Light around the sun, painted on one square instead of blurring the whole picture. */
const glowShader = {
  vertexShader: facing,
  fragmentShader: /* glsl */ `
    uniform vec3 uHot, uEmber;
    uniform float uPower;
    varying vec2 vAt;
    void main() {
      float away = length(vAt) / 1.9;
      // Warm and bright close to the sun, and the cool light of the web further out.
      vec3 light = mix(uEmber, vec3(1.0, 0.95, 0.85), 0.35) * exp(-away * away * 30.0) * 0.75 + uHot * exp(-away * 5.5) * 0.13;
      light *= (1.0 - smoothstep(0.6, 1.0, away));
      gl_FragColor = vec4(light * uPower, 1.0);
      #include <colorspace_fragment>
      ${LIGHT}
    }`,
}

/** The rays of the sun: the sound, as it is heard or spoken. Each ray is as long as its pitch is loud. */
const dialShader = {
  vertexShader: facing,
  fragmentShader: /* glsl */ `
    uniform vec3 uHot, uEmber;
    uniform float uShown;
    uniform float uLevel[${BANDS}];
    varying vec2 vAt;
    void main() {
      float away = length(vAt);
      float turn = fract(atan(vAt.x, -vAt.y) / 6.2831853 + 1.0);
      // The same on the left and on the right, low voices at the bottom.
      float half_ = abs(turn * 2.0 - 1.0) * 48.0;
      float level = uLevel[int(min(floor(half_) / 48.0 * ${BANDS}.0, ${LAST}.0))];
      float inside = smoothstep(0.3, 0.42, fract(half_)) * (1.0 - smoothstep(0.58, 0.7, fract(half_)));
      float reach = 0.35 + 0.014 + level * 0.42;
      float body = step(0.35, away) * (1.0 - smoothstep(reach - 0.02, reach, away));
      // White where it leaves the sun, the colour of the web where it ends.
      vec3 colour = mix(mix(uEmber, vec3(1.0, 0.95, 0.85), 0.5), uHot, smoothstep(0.35, 0.8, away));
      gl_FragColor = vec4(colour * inside * body * (0.1 + level * 1.2) * uShown, 1.0);
      #include <colorspace_fragment>
      ${LIGHT}
    }`,
}

const additive = {
  transparent: true, depthWrite: false, blending: CustomBlending, blendSrc: OneFactor, blendDst: OneFactor, blendSrcAlpha: OneFactor, blendDstAlpha: OneFactor,
} as const

export function reactor(count: number, nodes: number) {
  const hot = { value: new Color() }
  const cool = { value: new Color() }
  // The light of what is near the sun: gold while all is well.
  const ember = { value: new Color() }
  // What moves the sparks moves the web too: both read these very numbers.
  const moving = {
    uFlow: { value: 0 }, uTurn: { value: 0 }, uSwell: { value: 0 }, uRipple: { value: 0 }, uSaid: { value: 0 }, uEnergy: { value: 0 },
    uHeard: { value: new Float32Array(BANDS) },
  }
  const pixel = { value: 1 }
  const sparks = new ShaderMaterial({
    ...additive,
    vertexShader: sparkVertex,
    fragmentShader: sparkFragment,
    uniforms: {
      ...moving,
      uOrder: { value: 0 },
      // Fewer sparks are drawn larger, so the cloud keeps its weight.
      uSize: { value: 0.017 * (7000 / count) ** 0.3 }, uPixel: pixel,
      uScan: { value: 0 }, uScanAt: { value: 0 },
      uTouch: { value: new Vector3(0, 0, 1) }, uTouched: { value: 0 },
      uPoles: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector3(0, 0, 2)) },
      uTints: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector4(0, 0, 0, 0)) },
      uHot: hot, uCool: cool,
    },
  })
  const heart = new ShaderMaterial({
    ...heartShader,
    uniforms: { uFlow: { value: 0 }, uEnergy: { value: 0 }, uSaid: { value: 0 }, uHot: hot, uEmber: ember },
  })
  const glow = new ShaderMaterial({ ...additive, ...glowShader, depthTest: false, uniforms: { uHot: hot, uEmber: ember, uPower: { value: 0 } } })
  const dial = new ShaderMaterial({
    ...additive,
    ...dialShader,
    uniforms: { uHot: hot, uEmber: ember, uShown: { value: 1 }, uLevel: { value: new Float32Array(BANDS) } },
  })
  const cloud = new Points(sparkGeometry(count), sparks)
  cloud.frustumCulled = false
  const lights = { uHot: hot, uCool: cool, uEmber: ember }
  const signals = { uRun: { value: 0 }, uSignal: { value: 0 } }
  const woven = webGeometry(nodes)
  const threads = new LineSegments(woven.threads, new ShaderMaterial({ ...additive, ...threadShader, uniforms: { ...moving, ...lights, ...signals } }))
  const joints = new Points(
    woven.nodes,
    new ShaderMaterial({ ...additive, ...nodeShader, uniforms: { ...moving, ...lights, uSignal: signals.uSignal, uPixel: pixel, uSize: { value: 0.034 } } }),
  )
  threads.frustumCulled = joints.frustumCulled = false
  const glowMesh = new Mesh(new PlaneGeometry(3.8, 3.8), glow)
  glowMesh.renderOrder = -1
  return {
    hot: hot.value,
    cool: cool.value,
    ember: ember.value,
    cloud,
    threads,
    joints,
    signals,
    heart: new Mesh(new SphereGeometry(0.3, 48, 32), heart),
    glow: glowMesh,
    dial: new Mesh(new PlaneGeometry(1.9, 1.9), dial),
  }
}

export type Reactor = ReturnType<typeof reactor>
