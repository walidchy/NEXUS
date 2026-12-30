import {
  Camera, HalfFloatType, Mesh, NoBlending, PlaneGeometry, RGBFormat, type Scene, ShaderMaterial, UnsignedInt101111Type, Vector2, WebGLRenderTarget, type WebGLRenderer,
} from 'three'
import { renderer } from './renderer'

const vertexShader = /* glsl */ `varying vec2 vPlace; void main() { vPlace = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }`
const pass = (fragmentShader: string, uniforms: ShaderMaterial['uniforms']): ShaderMaterial =>
  new ShaderMaterial({ vertexShader, fragmentShader: `varying vec2 vPlace; ${fragmentShader}`, uniforms, blending: NoBlending, depthTest: false, depthWrite: false })

/** Four times half the size, and back up again: a wide soft glow for the price of a small blur. */
const LEVELS = 4

/**
 * Light in as few bits as show no steps. A graphics card without a memory of its own shares it with the processor, and
 * what counts there is how much of it a picture moves: with four samples a pixel, twice the bits and a depth that nothing
 * needs it was twelve times as much, for the same picture. Lines and lights are smooth by their shaders.
 */
const light = () => ({ depthBuffer: false, ...(renderer().small ? { type: UnsignedInt101111Type, format: RGBFormat } : { type: HalfFloatType }) })

/**
 * The eye the core is seen with: strong light spreads, and colours part a little towards the edge. What comes
 * out is light alone, on a clear ground, so the core can stand on any surface of the window.
 */
export class Lens {
  private readonly sharp = new WebGLRenderTarget(2, 2, light())
  private readonly down = Array.from({ length: LEVELS }, () => new WebGLRenderTarget(2, 2, light()))
  private readonly up = Array.from({ length: LEVELS - 1 }, () => new WebGLRenderTarget(2, 2, light()))
  private readonly sheet = new Mesh(new PlaneGeometry(2, 2))
  private readonly eye = new Camera()
  private readonly halve = pass(/* glsl */ `
    uniform sampler2D uPicture; uniform vec2 uTexel; uniform float uCut;
    void main() {
      vec3 sum = texture2D(uPicture, vPlace).rgb * 4.0
        + texture2D(uPicture, vPlace + uTexel).rgb + texture2D(uPicture, vPlace - uTexel).rgb
        + texture2D(uPicture, vPlace + uTexel * vec2(1.0, -1.0)).rgb + texture2D(uPicture, vPlace + uTexel * vec2(-1.0, 1.0)).rgb;
      vec3 colour = min(sum / 8.0, vec3(12.0));
      float light = max(colour.r, max(colour.g, colour.b));
      gl_FragColor = vec4(colour * (uCut > 0.0 ? smoothstep(uCut * 0.4, uCut * 1.6, light) : 1.0), 1.0);
    }`, { uPicture: { value: null }, uTexel: { value: new Vector2() }, uCut: { value: 0 } })
  private readonly twice = pass(/* glsl */ `
    uniform sampler2D uPicture, uUnder; uniform vec2 uTexel;
    void main() {
      vec3 sum = (texture2D(uPicture, vPlace + uTexel).rgb + texture2D(uPicture, vPlace - uTexel).rgb
        + texture2D(uPicture, vPlace + uTexel * vec2(1.0, -1.0)).rgb + texture2D(uPicture, vPlace + uTexel * vec2(-1.0, 1.0)).rgb) * 2.0
        + texture2D(uPicture, vPlace + uTexel * vec2(2.0, 0.0)).rgb + texture2D(uPicture, vPlace - uTexel * vec2(2.0, 0.0)).rgb
        + texture2D(uPicture, vPlace + uTexel * vec2(0.0, 2.0)).rgb + texture2D(uPicture, vPlace - uTexel * vec2(0.0, 2.0)).rgb;
      gl_FragColor = vec4(texture2D(uUnder, vPlace).rgb + sum / 12.0 * 0.9, 1.0);
    }`, { uPicture: { value: null }, uUnder: { value: null }, uTexel: { value: new Vector2() } })
  private readonly finish = pass(/* glsl */ `
    uniform sampler2D uPicture, uLight; uniform float uGlow, uPart, uRound;
    float grain(vec2 at) { return fract(sin(dot(at, vec2(12.9898, 78.233))) * 43758.5453); }
    void main() {
      vec2 off = vPlace - 0.5, part = off * dot(off, off) * 0.010 * uPart;
      vec3 c = vec3(texture2D(uPicture, vPlace + part).r, texture2D(uPicture, vPlace).g, texture2D(uPicture, vPlace - part).b) + texture2D(uLight, vPlace).rgb * uGlow;
      // It ends before the picture does, so no edge of the canvas is ever seen. The size of a word, it ends in a circle.
      vec2 rim = smoothstep(vec2(0.0), vec2(0.09), vPlace) * smoothstep(vec2(0.0), vec2(0.09), 1.0 - vPlace);
      c *= mix(rim.x * rim.y, smoothstep(0.50, 0.36, length(off)), uRound);
      c = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
      c = mix(c * 12.92, 1.055 * pow(max(c, 1e-5), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
      c = max(c + (grain(gl_FragCoord.xy) - 0.5) / 255.0, 0.0);
      gl_FragColor = vec4(c, max(c.r, max(c.g, c.b)));
    }`, { uPicture: { value: null }, uLight: { value: null }, uGlow: { value: 0.56 }, uPart: { value: 1 }, uRound: { value: 0 } })

  constructor(round = false) {
    this.finish.uniforms['uRound']!.value = Number(round)
    this.sheet.frustumCulled = false
  }

  /** `width` and `height` are real pixels. */
  draw(gl: WebGLRenderer, scene: Scene, camera: Camera, width: number, height: number): void {
    if (this.sharp.width !== width || this.sharp.height !== height) {
      this.sharp.setSize(width, height)
      for (const targets of [this.down, this.up])
        targets.forEach((target, index) => target.setSize(Math.max(2, width >> (index + 1)), Math.max(2, height >> (index + 1))))
    }
    const before = gl.autoClear
    gl.autoClear = false
    gl.setRenderTarget(this.sharp)
    gl.setClearColor(0x000000, 1)
    gl.clear()
    gl.render(scene, camera)

    let from = this.sharp
    this.down.forEach((into, index) => {
      this.halve.uniforms['uCut']!.value = index === 0 ? 0.4 : 0
      this.pour(gl, this.halve, from, into, 1)
      from = into
    })
    for (let index = LEVELS - 2; index >= 0; index -= 1) {
      this.twice.uniforms['uUnder']!.value = this.down[index]!.texture
      this.pour(gl, this.twice, from, this.up[index]!, 0.5)
      from = this.up[index]!
    }
    this.finish.uniforms['uPicture']!.value = this.sharp.texture
    this.finish.uniforms['uLight']!.value = from.texture
    this.show(gl, this.finish, null)
    gl.autoClear = before
  }

  private pour(gl: WebGLRenderer, material: ShaderMaterial, from: WebGLRenderTarget, into: WebGLRenderTarget, wide: number): void {
    material.uniforms['uPicture']!.value = from.texture
    ;(material.uniforms['uTexel']!.value as Vector2).set(wide / from.width, wide / from.height)
    this.show(gl, material, into)
  }

  private show(gl: WebGLRenderer, material: ShaderMaterial, into: WebGLRenderTarget | null): void {
    this.sheet.material = material
    gl.setRenderTarget(into)
    gl.render(this.sheet, this.eye)
  }

  dispose(): void {
    for (const target of [this.sharp, ...this.down, ...this.up]) target.dispose()
    for (const material of [this.halve, this.twice, this.finish]) material.dispose()
    this.sheet.geometry.dispose()
  }
}
