import { Component, lazy, type ReactNode, Suspense, useCallback, useMemo, useRef, useState } from 'react'
import { useStill } from '@/lib/motion'
import type { Phase, Plan } from '@/lib/types'
import { useStore } from '@/state/store'
import Flat from './Flat'
import { LOOKS, type Preset, progress, satellites } from './pose'

const Scene = lazy(() => import('./Scene'))

/** Names of what draws where there is no graphics card, or none that works: the processor, one dot after another. */
const ON_THE_PROCESSOR = /swiftshader|llvmpipe|softpipe|software|basic render/i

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
    works = glows && (!ON_THE_PROCESSOR.test(name) || new URLSearchParams(location.search).has('scene'))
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

/** How far this computer had to step down from the whole net. The next start tries again from the top. */
type Step = 'whole' | 'light' | 'flat'
let down: Step = 'whole'

export function Core({ phase, plan, onPick, picked, labels = true, kept = 0, small = false }: CoreProps) {
  // On battery, or where the whole net is too much, the core has fewer nodes and draws fewer pictures a second. Where
  // that is too much as well, it is drawn without the graphics card.
  const battery = useStore((state) => state.vitals.at(-1)?.charging === false)
  const [step, setStep] = useState<Step>(() => (has3D() ? down : 'flat'))
  const flat = step === 'flat'
  const preset: Preset = small ? 'small' : battery || step === 'light' ? 'eco' : 'balanced'
  const still = useStill()
  const marks = useRef(new Map<string, HTMLElement>())
  const around = useMemo(() => satellites(plan), [plan])
  // The graphics card went away. What draws after a crash may be the processor, so the next core looks again.
  const fall = useCallback(() => {
    works = null
    setStep('flat')
  }, [])
  const lag = useCallback(() => setStep((down = preset === 'balanced' ? 'light' : 'flat')), [preset])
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
