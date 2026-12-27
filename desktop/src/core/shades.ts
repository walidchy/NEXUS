import { BANDS } from '@/lib/levels'
import { MAX_SATELLITES } from './pose'

/** The last second of what happened, fifty times a second: x is sound, and y, z and w are three trains of thought. */
export const PAST = 48
export const TICK = 0.02
/** How many memories can light up at the same time. */
export const TRACES = 3

/** What every shader of the core shares. Colours are linear light. */
export const COMMON = /* glsl */ `
  uniform vec2 uSize; uniform vec3 uHand; uniform vec4 uMood;
  uniform float uPixel, uTime, uFlow, uRun, uWay, uEnergy, uComb, uTwist, uSwell, uScan, uScanAt, uWake, uFail, uKick, uSound, uBorn, uKept;
  uniform float uBands[${BANDS}]; uniform vec4 uPast[${PAST}]; uniform vec3 uTrace[${TRACES}];
  const float TAU = 6.2831853, FOCUS = 0.45;
  const vec3 PERI = vec3(0.100, 0.140, 0.88), LILAC = vec3(0.46, 0.43, 1.0), TEAL = vec3(0.025, 0.30, 0.72), PLUM = vec3(0.175, 0.095, 0.86);
  const vec3 CYAN = vec3(0.053, 0.776, 0.905), GOLD = vec3(1.0, 0.44, 0.085);
  mat2 turn(float by) { float c = cos(by), s = sin(by); return mat2(c, -s, s, c); }
  float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
  /** A slow drift. Three waves that never meet again cost far less than noise, and look the same here. */
  vec3 drift(vec3 p) { return sin(p.yzx * 3.1 + p.zxy * 1.9 + uTime * vec3(0.31, 0.27, 0.23)) * 0.32 + sin(p.zxy * 5.3 - uTime * vec3(0.19, 0.24, 0.29)) * 0.14; }
  float band(float at) { float f = clamp(at, 0.0, 1.0) * ${(BANDS - 1).toFixed(1)}; int i = int(f); return mix(uBands[i], uBands[min(i + 1, ${BANDS - 1})], fract(f)); }
  vec4 past(float seconds) { float f = clamp(seconds / ${TICK.toFixed(3)}, 0.0, ${(PAST - 2).toFixed(1)}); int i = int(f); return mix(uPast[i], uPast[i + 1], fract(f)); }
  /** The mood of a phase takes over every colour, and leaves its brightness alone. */
  vec3 mood(vec3 c) { float light = max(c.r, max(c.g, c.b)) * 0.55 + dot(c, vec3(0.15)); return mix(c, uMood.rgb * light * 1.25, uMood.w); }
  float born() { return smoothstep(0.45, 1.0, uBorn); }
`

/** How the net moves. Its lines, its nerves and its lights all ask here. */
export const PLACE = /* glsl */ `
  vec3 place(vec3 p, vec4 k) {
    float r = length(p); vec3 way = p / max(r, 1e-4);
    vec3 q = p + drift(p) * (0.13 + uFail * 0.16) * smoothstep(0.2, 0.8, r);
    // Awake it opens. Thinking, it draws together and winds itself up, layer against layer.
    q *= 1.0 + uSwell * 0.20 + uKick * 0.05 - uComb * 0.085 - uFail * 0.07;
    q.xz = turn(uTwist * 0.55 * sin(r * 2.6 - uTime * 0.55)) * q.xz;
    // A voice lifts it at the height of its pitch, and every word pushes a wave through it.
    q += way * r * band(abs(way.y) * 0.9 + 0.1 * sin(way.x * 9.0)) * 0.20;
    q += way * (past(r * 0.40).x * 0.085 * (1.0 - uWake) - past(max(1.6 - r, 0.0) * 0.40).x * 0.05 * uWake);
    q.y -= uFail * r * r * 0.07;
    // It is born out of scattered dust, the middle first.
    float b = 1.0 - pow(1.0 - clamp(uBorn * 1.5 - r * 0.30, 0.0, 1.0), 3.0);
    vec3 lost = p * (2.3 + 1.5 * hash(p.x * 9.1 + p.y * 3.7));
    lost.xz = turn(1.7 * (1.0 - b)) * lost.xz;
    return mix(lost, q, b);
  }
`

/** The colour of a place, what shines on it from outside, and how far away it is. */
export const SHADE = /* glsl */ `
  uniform vec4 uSeat[${MAX_SATELLITES}], uSeatLook[${MAX_SATELLITES}];
  void shade(vec3 at, vec4 k) {
    float r = length(at);
    vec3 n = sin(at * 2.3 + vec3(0.7, 2.1, 4.4)) * cos(at.yzx * 1.7 + 1.3);
    vec3 far = mix(PERI * 1.35, PLUM * 1.15, smoothstep(0.05, 0.75, n.x));
    far = mix(far, TEAL, smoothstep(0.10, 0.80, n.y) * 0.85);
    vTone = mix(LILAC * 1.05 + 0.08, far, smoothstep(0.25, 0.85, r));
    vGlow = vec3(0.0);
    // Every step lights the part of the net it stands in, in the colour of its state.
    for (int i = 0; i < ${MAX_SATELLITES}; i++) {
      float near = smoothstep(0.92, 0.12, length(at - uSeat[i].xyz * 0.80)) * uSeat[i].w * uSeatLook[i].w;
      vGlow += uSeatLook[i].rgb * near;
    }
    float sheet = at.y - uScanAt;
    vGlow += (CYAN + LILAC * 0.3) * exp(-sheet * sheet * 60.0) * uScan * 0.9;
    vec2 hand = at.xy * 6.2 / (6.2 - at.z) - uHand.xy;
    vGlow += (LILAC * 0.6 + CYAN * 0.4) * exp(-dot(hand, hand) * 13.0) * uHand.z * smoothstep(-0.7, 0.6, at.z) * 0.8;
    vDim = mix(0.10, 1.30, smoothstep(-1.45, 1.25, at.z)) * born() * (1.0 - uFail * 0.4);
  }
`

/** What passes through a node or a thread at this moment, by its real distance in the net. */
const PASSING = /* glsl */ `
  // Never so loud that the net goes white: it is the difference that the eye reads.
  float sound(float seconds, float back) { float v = pow(mix(past(seconds).x, past(back).x, uWake), 2.0) * mix(0.85, 0.55, uWake); return v / (1.0 + v * 1.1); }
  float word() { return sound(vD.x * 0.050, max(14.0 - vD.x, 0.0) * 0.050); }
  float thought() { vec3 t = vec3(past(vD.y * 0.040).y, past(vD.z * 0.040).z, past(vD.w * 0.040).w); return dot(t * t, vec3(0.42)); }
`

export const THREAD = /* glsl */ `${PASSING}
  vec3 look() {
    float go = word() * mix(0.10, 1.0, vK.z) + thought() * mix(0.35, 1.0, vK.z);
    float torn = 1.0 - uFail * step(0.35, hash(vK.x * 91.0 + floor(uTime * 2.0 + vK.x * 7.0)));
    vec3 c = vTone * (0.075 + uEnergy * 0.125) + (LILAC * 0.9 + 0.20) * go * 0.72 + vGlow * (0.34 + go * 0.6);
    return mood(c) * torn;
  }`

/** On the nerves a word travels as sparks with a tail, ahead of the slow net around them. Group 1 is a bridge, 2 a feeler. */
export const NERVE = /* glsl */ `${PASSING}
  vec3 look() {
    float bridge = step(0.5, vK.y) * step(vK.y, 1.5), feeler = step(1.5, vK.y);
    float at = fract(vD.x * 0.62 - uRun * (0.75 + vK.x * 0.5) + vK.x * 9.0);
    at = mix(1.0 - at, at, step(0.0, uWay));
    float spark = pow(at, 30.0) * 2.4 + pow(at, 7.0) * 0.26;
    float busy = (0.16 + uEnergy * 0.30 + uComb * 0.55 + uSound * 0.6 + uKick * 0.6) * mix(1.0, 0.55, bridge);
    float loud = sound(vD.x * 0.30, max(2.4 - vD.x, 0.0) * 0.30);
    vec3 c = mix(LILAC * 0.95 + 0.10, vTone * 1.3, smoothstep(0.0, 0.9, vD.y)) * (0.10 + uEnergy * 0.20) * mix(1.0, 0.45, bridge);
    c += (LILAC * 0.7 + 0.75) * spark * busy + (LILAC + 0.35) * loud * 0.46 * mix(1.0, 0.4, bridge) + vGlow * (0.45 + spark);
    c = mix(c, (PERI * 0.9 + LILAC * 0.25) * (0.05 + uEnergy * 0.13) + (LILAC + 0.4) * (spark * busy * 0.75 + loud * 0.55) + vGlow * 0.2, feeler);
    return mood(c) * mix(1.0, pow(1.0 - vD.y, 1.3), feeler);
  }`

/** Group is the number of the memory that stands here, or -1. */
export const NODE = /* glsl */ `${PASSING}
  vec3 look() {
    float go = word(), idea = thought(), beat = 0.68 + 0.32 * sin(uTime * (0.5 + vK.x * 1.7) + vK.x * 40.0);
    vec3 c = mix(vTone, LILAC + 0.30, vK.z * 0.40) * (0.24 + uEnergy * 0.50 + vK.z * 0.42) * beat;
    c += (LILAC + 0.34) * (go + idea) * (0.46 + vK.z * 0.85) + vGlow * (0.75 + go + vK.z * 0.7);
    if (vK.y > -0.5 && vK.y < uKept) {
      float called = 0.0;
      for (int i = 0; i < ${TRACES}; i++) if (abs(uTrace[i].x - vK.y) < 0.5) called += exp(-pow((uTrace[i].y - 1.12) * 5.0, 2.0)) * uTrace[i].z;
      c = GOLD * (0.75 + uEnergy * 0.7 + 0.35 * sin(uTime * 1.1 + vK.x * 30.0)) + vec3(1.0, 0.62, 0.25) * (idea * 1.5 + go + called * 7.0);
    }
    return mood(c);
  }`

/** The way from the heart to one memory, seen only while something runs along it. */
export const TRAIL = /* glsl */ `
  vec3 look() {
    float light = 0.0;
    for (int i = 0; i < ${TRACES}; i++) {
      if (abs(uTrace[i].x - vK.y) > 0.5) continue;
      float behind = uTrace[i].y - vD.x;
      light += (step(0.0, behind) * exp(-behind * 2.6) * 0.55 + exp(-behind * behind * 260.0) * 2.2) * uTrace[i].z;
    }
    return mood(vec3(1.0, 0.56, 0.18)) * light * 3.0;
  }`

export const AIR = /* glsl */ `
  vec3 look() { return mood(vTone * (0.014 + uEnergy * 0.020 + past(vD.x * 0.35).x * 0.05) + vGlow * 0.05); }`

/** The two shells of the heart. */
export const SHELL_PLACE = /* glsl */ `
  vec3 place(vec3 p, vec4 k) {
    vec3 way = normalize(p);
    float rough = 0.5 + 0.5 * sin(way.x * 7.0 + uTime) * sin(way.y * 6.0 - uTime * 1.3) * sin(way.z * 8.0 + uTime * 0.7);
    return p * (1.0 + rough * 0.08 + band(abs(way.y) * 1.1) * rough * 0.75 + uKick * 0.25 - uFail * 0.15) * smoothstep(0.0, 0.35, uBorn);
  }`
export const SHELL_SHADE = /* glsl */ `
  void shade(vec3 at, vec4 k) { vTone = LILAC * 0.9 + 0.24; vGlow = vec3(0.0); vDim = mix(0.12, 1.0, smoothstep(-0.28, 0.28, at.z)); }`
export const SHELL_LINE = /* glsl */ `
  vec3 look() { float run = pow(0.5 + 0.5 * sin(vK.x * 40.0 + uTime * (1.0 + uComb * 6.0)), 8.0); return mood(vTone * (0.12 + uEnergy * 0.30 + uSound * 0.3 + run * (0.10 + uComb * 0.5))); }`
export const SHELL_DOT = /* glsl */ `
  vec3 look() { return mood((vTone + 0.1) * (0.35 + uEnergy * 0.65 + uSound * 0.7)); }`

/** Fine dust on wide slow orbits. It passes behind the net and in front of it, and that is what says how large the net is. */
export const DUST_PLACE = /* glsl */ `
  vec3 place(vec3 p, vec4 k) {
    float at = p.x + uFlow * 0.16 / pow(p.y, 1.2) + uTime * 0.05 / p.y;
    float r = p.y * (1.0 - uWake * 0.05 + past(p.y * 0.30).x * 0.05) * mix(1.9, 1.0, smoothstep(0.0, 1.0, uBorn));
    vec3 q = vec3(cos(at) * r, p.z * (1.0 + 0.2 * sin(at * 3.0)), sin(at) * r);
    q.yz = turn(-0.34) * q.yz; q.xy = turn(0.30) * q.xy;
    return q;
  }`
export const DUST_SHADE = /* glsl */ `
  void shade(vec3 at, vec4 k) { vTone = mix(PERI * 0.9, LILAC * 0.8, k.x); vGlow = (LILAC + 0.3) * past(length(at) * 0.30).x * 0.22; vDim = mix(0.25, 1.15, smoothstep(-2.4, 2.0, at.z)); }`
export const DUST = /* glsl */ `
  vec3 look() { float glint = pow(0.5 + 0.5 * sin(uTime * (0.6 + vK.x * 2.0) + vK.x * 90.0), 6.0); return mood(vTone * (0.13 + vK.y * 0.12 + glint * 0.55) * (0.5 + uEnergy * 0.8) + vGlow); }`

/** Step `k.y` is tied to the heart, or to the step it waits for. So a plan is drawn as the way it will really go. */
export const PLAN_PLACE = /* glsl */ `
  uniform vec4 uSeat[${MAX_SATELLITES}]; uniform vec3 uRoot[${MAX_SATELLITES}];
  vec3 place(vec3 p, vec4 k) {
    int i = int(k.y + 0.5); vec3 to = uSeat[i].xyz, from = uRoot[i];
    float inner = step(length(from), 0.01); from = mix(from, normalize(to) * 0.36, inner);
    vec3 way = to - from, side = normalize(vec3(-way.y, way.x, 0.6));
    return from + way * p.x + side * sin(p.x * 3.14159) * (0.12 + 0.04 * sin(uTime * 0.5 + k.y)) * mix(1.4, 1.0, inner) * length(way);
  }`
export const PLAN_SHADE = /* glsl */ `
  uniform vec4 uSeatLook[${MAX_SATELLITES}]; uniform vec2 uSeatRun[${MAX_SATELLITES}];
  void shade(vec3 at, vec4 k) { int i = int(k.y + 0.5); vTone = uSeatLook[i].rgb; vGlow = vec3(uSeatRun[i], 0.0); vDim = uSeat[i].w; }`
/** vGlow.x is how much the step is at work, vGlow.y whether it is finished. */
export const PLAN_LINE = /* glsl */ `
  vec3 look() {
    float at = fract(vD.x * 1.6 - uTime * 0.9), spark = pow(at, 22.0) * 2.4 + pow(at, 5.0) * 0.4;
    float dashed = smoothstep(0.35, 0.45, abs(fract(vD.x * 26.0) - 0.5) * 2.0);
    return vTone * (mix(0.32 * dashed, 0.55, max(vGlow.x, vGlow.y)) + spark * vGlow.x * 1.6);
  }`
export const PLAN_DOT = /* glsl */ `
  vec3 look() { return vTone * (0.7 + vGlow.x * (1.4 + 0.5 * sin(uTime * 4.0)) + vGlow.y * 0.9) + 0.25 * vGlow.x; }`
