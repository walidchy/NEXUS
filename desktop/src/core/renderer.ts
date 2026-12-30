import { Cost } from './cost'

/** Names of what draws where there is no graphics card, or none that works: the processor, one dot after another. */
const ON_THE_PROCESSOR = /swiftshader|llvmpipe|softpipe|software|basic render/i

export interface Renderer {
  /** As the driver writes it, and empty where this window has no 3D at all. */
  name: string
  /** The processor draws. That would keep a laptop busy with nothing else. */
  processor: boolean
  /** A graphics card that can add up light in half numbers, which the glow of the core is made of. */
  works: boolean
  /** It can do that in half the bits too. */
  small: boolean
}

let found: Renderer | null = null

/** What draws in this window. It is looked up once, and again after the graphics card went away. */
export function renderer(): Renderer {
  if (found) return found
  found = { name: '', processor: false, works: false, small: false }
  try {
    const gl = document.createElement('canvas').getContext('webgl2')
    const info = gl?.getExtension('WEBGL_debug_renderer_info')
    const name = info ? String(gl?.getParameter(info.UNMASKED_RENDERER_WEBGL)) : ''
    const processor = ON_THE_PROCESSOR.test(name)
    const small = Boolean(gl?.getExtension('EXT_color_buffer_float'))
    const glows = small || Boolean(gl?.getExtension('EXT_color_buffer_half_float'))
    found = { name, processor, works: glows && !processor, small }
    gl?.getExtension('WEBGL_lose_context')?.loseContext()
  } catch {
    // Without 3D there is nothing to know about it.
  }
  return found
}

/** After a crash another one may draw, so the next look is a new one. */
export function lookAgain(): void {
  found = null
}

/** Who draws the core here, in words for the user. The names of drivers come wrapped in the layer that calls them. */
export function drawnBy({ name, processor, works }: Renderer = renderer(), each = Cost.last): string {
  if (processor) return 'The processor draws this window, because Windows has no driver here that works with the graphics card. The core is drawn flat to spare it.'
  if (!works) return 'The core is drawn flat, because this window has no 3D.'
  const pace = each === null ? '' : `, in ${each.toFixed(1)} ms a picture`
  return `The core is drawn by ${/^ANGLE \([^,]+, (.+?)(?: \(0x[\da-f]+\))? (?:Direct3D|OpenGL|Vulkan|Metal)/i.exec(name)?.[1] ?? name}${pace}.`
}
