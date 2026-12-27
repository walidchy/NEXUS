import { Component, lazy, type ReactNode, Suspense, useCallback, useMemo, useRef, useState } from 'react'
import { useStill } from '@/lib/motion'
import type { Phase, Plan } from '@/lib/types'
import { useStore } from '@/state/store'
import Flat from './Flat'
import { LOOKS, type Preset, progress, satellites } from './pose'

const Scene = lazy(() => import('./Scene'))

let works: boolean | null = null
/**
 * A software renderer counts as no 3D: it would keep a laptop busy to draw the same picture. So does a graphics card
 * that cannot add up light in half numbers, which the glow is made of.
 */
function has3D(): boolean {
  if (works !== null) return works
  if (new URLSearchParams(location.search).has('flat')) return (works = false)
  try {
    const gl = document.createElement('canvas').getContext('webgl2')
    const info = gl?.getExtension('WEBGL_debug_renderer_info')
    const name = info ? String(gl?.getParameter(info.UNMASKED_RENDERER_WEBGL)) : ''
    const glows = Boolean(gl?.getExtension('EXT_color_buffer_float') ?? gl?.getExtension('EXT_color_buffer_half_float'))
    works = glows && (!/swiftshader|llvmpipe|software/i.test(name) || new URLSearchParams(location.search).has('scene'))
    gl?.getExtension('WEBGL_lose_context')?.loseContext()
  } catch {
    works = false
  }
  return works
}

class Guard extends Component<{ children: ReactNode; onFail: () => void }, { failed: boolean }> {
  override state = { failed: false }
  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true }
  }
  override componentDidCatch(): void {
    this.props.onFail()
  }
  override render(): ReactNode {
    return this.state.failed ? null : this.props.children
  }
}

interface CoreProps {
  phase: Phase
  plan?: Plan | null
  /** Shows the step a satellite stands for. */
  onPick?: (step: string) => void
  picked?: string | null
  labels?: boolean
  /** How many memories the user keeps. */
  kept?: number
  /** The size of a word, as in the overlay. */
  small?: boolean
}

/** Set when this computer could not keep up with the whole net. The next start tries again. */
let slow = false

export function Core({ phase, plan, onPick, picked, labels = true, kept = 0, small = false }: CoreProps) {
  // On battery, or where the whole net is too much, the core has fewer nodes and draws fewer pictures a second.
  const battery = useStore((state) => state.vitals.at(-1)?.charging === false)
  const [light, setLight] = useState(slow)
  const preset: Preset = small ? 'small' : battery || light ? 'eco' : 'balanced'
  const still = useStill()
  const [flat, setFlat] = useState(() => !has3D())
  const marks = useRef(new Map<string, HTMLElement>())
  const around = useMemo(() => satellites(plan), [plan])
  const fall = useCallback(() => setFlat(true), [])
  const lag = useCallback(() => {
    slow = true
    setLight(true)
  }, [])
  const shared = { phase, around, done: progress(plan), kept, preset, still, marks }

  return (
    <div className="absolute inset-0" data-core={phase} data-renderer={flat ? 'flat' : 'scene'}>
      {flat ? (
        <Flat {...shared} />
      ) : (
        <Guard onFail={fall}>
          <Suspense fallback={null}>
            <Scene key={preset} {...shared} onFail={fall} onLag={lag} />
          </Suspense>
        </Guard>
      )}
      {labels &&
        around.map((satellite) => (
          <button
            key={satellite.id}
            ref={(element) => {
              if (element) marks.current.set(satellite.id, element)
              else marks.current.delete(satellite.id)
            }}
            type="button"
            onClick={() => onPick?.(satellite.id)}
            aria-label={`Step ${satellite.number}: ${satellite.title}`}
            className="group absolute top-0 left-0 opacity-0"
          >
            <span
              className="num absolute top-3 left-3 grid h-6 min-w-6 place-items-center rounded-full border bg-graphite/80 px-1.5 text-ink transition-colors group-hover:bg-raised"
              style={{ borderColor: picked === satellite.id ? 'var(--color-ink)' : LOOKS[satellite.state].css }}
            >
              {satellite.number}
            </span>
          </button>
        ))}
    </div>
  )
}
