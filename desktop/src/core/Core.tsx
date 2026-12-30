import { Component, lazy, type ReactNode, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useStill } from '@/lib/motion'
import type { Phase, Plan } from '@/lib/types'
import { useStore } from '@/state/store'
import Flat from './Flat'
import { LOOKS, LESS, type Preset, progress, satellites } from './pose'
import { lookAgain, renderer } from './renderer'

const Scene = lazy(() => import('./Scene'))

/** The flat picture can be asked for in the address, and so can the scene where the processor would draw it. */
function has3D(): boolean {
  const asked = new URLSearchParams(location.search)
  return !asked.has('flat') && (renderer().works || (renderer().processor && asked.has('scene')))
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

/**
 * What this computer turned out to manage. It is kept, so that the core does not change its look after every start. The name
 * is a new one since 1.1: a picture takes a small part of what it took, so what was too much before is found out again.
 */
const KEPT = 'nexus.core.light'
/** How long the picture without a graphics card stands in after it went away, and how often in a row it may do so. */
const BACK_AFTER = 1500
const OFTEN = 5

function managed(): Preset {
  try {
    const kept = localStorage.getItem(KEPT)
    return kept === 'steady' || kept === 'eco' || kept === 'least' ? kept : 'balanced'
  } catch {
    return 'balanced'
  }
}

function manages(preset: Preset): void {
  try {
    localStorage.setItem(KEPT, preset)
  } catch {
    // It finds out again at the next start.
  }
}

export function Core({ phase, plan, onPick, picked, labels = true, kept = 0, small = false }: CoreProps) {
  // Where that is too much, the core is drawn less often, then with fewer nodes, and then less often again. It never turns
  // into another picture for that. On battery it draws less often, and looks the same.
  const battery = useStore((state) => state.vitals.at(-1)?.charging === false)
  const [size, setSize] = useState<Preset>(managed)
  const [flat, setFlat] = useState(() => !has3D())
  const losses = useRef(0)
  const preset: Preset = small ? 'small' : size
  const still = useStill()
  const marks = useRef(new Map<string, HTMLElement>())
  const around = useMemo(() => satellites(plan), [plan])
  // Windows takes the graphics card away for a moment, after sleep or when a driver starts again. What draws after that
  // may be the processor, so it is looked up again, and the core comes back as it was.
  const fall = useCallback(() => {
    losses.current += 1
    lookAgain()
    setFlat(true)
  }, [])
  useEffect(() => {
    if (!losses.current) return
    if (!flat) {
      const well = setTimeout(() => (losses.current = 0), 60_000)
      return () => clearTimeout(well)
    }
    if (losses.current > OFTEN) return
    const back = setTimeout(() => {
      lookAgain()
      if (has3D()) setFlat(false)
    }, BACK_AFTER * losses.current)
    return () => clearTimeout(back)
  }, [flat])
  const lag = useCallback(() => {
    const less = LESS[preset]
    if (!less) return
    manages(less)
    setSize(less)
  }, [preset])
  const shared = { phase, around, done: progress(plan), kept, preset, still, marks }

  return (
    <div className="absolute inset-0" data-core={phase} data-renderer={flat ? 'flat' : 'scene'}>
      {flat ? (
        <Flat {...shared} />
      ) : (
        <Guard onFail={fall}>
          <Suspense fallback={null}>
            <Scene key={preset} {...shared} sparing={battery} onFail={fall} onLag={lag} />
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
