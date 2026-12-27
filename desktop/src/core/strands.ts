import {
  AdditiveBlending, BufferGeometry, Float32BufferAttribute, InstancedBufferAttribute, InstancedBufferGeometry, Mesh, Points, ShaderMaterial,
} from 'three'
import type { Point } from './net'

export type Four = readonly [number, number, number, number]

/** A straight line with a real width. `a` and `b` are what is known at its two ends, `k` what is known of the whole: seed, group, spare, width. */
export interface Strand { from: Point; to: Point; a: Four; b: Four; k: Four }
/** A light. `d` is what is known at its place, `k` is seed, group, spare and size. */
export interface Light { at: Point; d: Four; k: Four }

interface Look {
  /** What every shader of the core shares. */
  common: string
  uniforms: ShaderMaterial['uniforms']
  /** GLSL: `vec3 place(vec3 p, vec4 k)`. Lines and lights that belong together move by the same rule, so nothing comes apart. */
  place: string
  /** GLSL: `void shade(vec3 at, vec4 k)`. Sets vTone, vGlow and vDim: all that changes slowly is worked out at the ends, not in every pixel. */
  shade: string
  /** GLSL: `vec3 look()`. */
  look: string
  /** Of a line or a light of size 1, in units of the core. */
  size: number
  /** How fast things lose their sharpness in front of and behind the place the eye rests on. */
  blur?: number
}

const pack = <T>(rows: readonly T[], width: number, read: (row: T) => readonly number[]): Float32Array => {
  const packed = new Float32Array(rows.length * width)
  rows.forEach((row, index) => packed.set(read(row), index * width))
  return packed
}
const number = (value: number): string => value.toFixed(5)
const VARYINGS = 'varying vec4 vD, vK; varying vec3 vAt, vTone, vGlow; varying float vDim, vThin;'
const GLOWING = { transparent: true, blending: AdditiveBlending, depthWrite: false } as const

export function strands(rows: readonly Strand[], { common, uniforms, place, shade, look, size, blur = 0 }: Look): Mesh<InstancedBufferGeometry, ShaderMaterial> {
  const geometry = new InstancedBufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute([0, -1, 0, 1, -1, 0, 0, 1, 0, 1, 1, 0], 3))
  geometry.setIndex([0, 1, 2, 2, 1, 3])
  geometry.setAttribute('aFrom', new InstancedBufferAttribute(pack(rows, 3, (row) => row.from), 3))
  geometry.setAttribute('aTo', new InstancedBufferAttribute(pack(rows, 3, (row) => row.to), 3))
  geometry.setAttribute('aA', new InstancedBufferAttribute(pack(rows, 4, (row) => row.a), 4))
  geometry.setAttribute('aB', new InstancedBufferAttribute(pack(rows, 4, (row) => row.b), 4))
  geometry.setAttribute('aK', new InstancedBufferAttribute(pack(rows, 4, (row) => row.k), 4))
  geometry.instanceCount = rows.length
  const mesh = new Mesh(geometry, new ShaderMaterial({
    ...GLOWING,
    uniforms,
    vertexShader: /* glsl */ `${common}
      attribute vec3 aFrom, aTo; attribute vec4 aA, aB, aK; varying float vSide; ${VARYINGS}
      ${place}
      ${shade}
      void main() {
        vec4 from = modelMatrix * vec4(place(aFrom, aK), 1.0), to = modelMatrix * vec4(place(aTo, aK), 1.0);
        vec4 a = projectionMatrix * viewMatrix * from, b = projectionMatrix * viewMatrix * to, here = mix(a, b, position.x);
        vec2 wide = vec2(uSize.x / uSize.y, 1.0), way = (b.xy / b.w - a.xy / a.w) * wide;
        way /= max(length(way), 1e-5);
        float thick = aK.w * ${number(size)} * uPixel / here.w;
        // Thinner than a pixel is drawn as a pixel, and fainter instead.
        vThin = min(thick, 1.0);
        thick = max(thick, 1.0);
        vAt = mix(from.xyz, to.xyz, position.x);
        float soft = abs(vAt.z - FOCUS) * ${number(blur)} * uPixel / here.w;
        vThin *= thick / (thick + soft);
        here.xy += vec2(-way.y, way.x) / wide * position.y * (thick + soft) * 2.0 / uSize.y * here.w;
        vD = mix(aA, aB, position.x); vK = aK; vSide = position.y;
        shade(vAt, aK);
        gl_Position = here;
      }`,
    fragmentShader: /* glsl */ `${common}
      varying float vSide; ${VARYINGS}
      ${look}
      void main() { gl_FragColor = vec4(max(look(), 0.0) * (exp(-vSide * vSide * 3.2) - 0.04) * vThin * vDim, 1.0); }`,
  }))
  mesh.frustumCulled = false
  return mesh
}

/** `haze` is a wide soft light without a middle, for the air around a knot. */
export function lights(rows: readonly Light[], { common, uniforms, place, shade, look, size, blur = 0, haze = false }: Look & { haze?: boolean }): Points<BufferGeometry, ShaderMaterial> {
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute(pack(rows, 3, (row) => row.at), 3))
  geometry.setAttribute('aD', new Float32BufferAttribute(pack(rows, 4, (row) => row.d), 4))
  geometry.setAttribute('aK', new Float32BufferAttribute(pack(rows, 4, (row) => row.k), 4))
  const points = new Points(geometry, new ShaderMaterial({
    ...GLOWING,
    uniforms,
    vertexShader: /* glsl */ `${common}
      attribute vec4 aD, aK; varying float vSoft; ${VARYINGS}
      ${place}
      ${shade}
      void main() {
        vec4 at = modelMatrix * vec4(place(position, aK), 1.0);
        vD = aD; vK = aK; vAt = at.xyz;
        shade(vAt, aK);
        gl_Position = projectionMatrix * viewMatrix * at;
        float wide = aK.w * ${number(size)} * uPixel / gl_Position.w * 5.0;
        vThin = pow(min(wide / 3.0, 1.0), 2.0);
        wide = max(wide, 3.0);
        float soft = abs(at.z - FOCUS) * ${number(blur)} * uPixel / gl_Position.w * 5.0;
        vSoft = soft / (wide + soft);
        vThin *= pow(1.0 - vSoft, 1.44);
        gl_PointSize = min(wide + soft, ${haze ? '520.0' : '260.0'});
      }`,
    fragmentShader: /* glsl */ `${common}
      varying float vSoft; ${VARYINGS}
      ${look}
      void main() {
        float r = length(gl_PointCoord - 0.5) * 2.0;
        float disc = ${haze ? 'pow(max(1.0 - r * r, 0.0), 3.0)' : 'mix(smoothstep(0.34, 0.20, r) + pow(max(1.0 - r, 0.0), 3.0) * 0.38, smoothstep(0.95, 0.35, r) * 0.55, vSoft)'};
        gl_FragColor = vec4(max(look(), 0.0) * disc * vThin * vDim, 1.0);
      }`,
  }))
  points.frustumCulled = false
  return points
}
