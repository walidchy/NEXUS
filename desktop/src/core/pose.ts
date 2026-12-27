import type { Phase, Plan, Step, StepState } from '@/lib/types'

/**
 * What the core looks like in each phase. Every number here is reached smoothly by the scene, and
 * every phase comes from the service: nothing moves without a cause.
 */
export interface Pose {
  /** How far the cloud of sparks swells away from the sun. */
  stand: number
  /** 0 is a loose drift, 1 is sparks running in clean lanes. */
  comb: number
  /** How fast everything moves. */
  flow: number
  /** How brightly the sun and the sparks burn. */
  energy: number
  /** A band of light that walks over the surface while something is checked. */
  scan: number
}

export const POSES: Record<Phase, Pose> = {
  idle: { stand: 0.1, comb: 0, flow: 0.16, energy: 0.42, scan: 0 },
  listening: { stand: 0.3, comb: 0.1, flow: 0.3, energy: 0.8, scan: 0 },
  understanding: { stand: 0.12, comb: 1, flow: 1.5, energy: 0.95, scan: 0 },
  planning: { stand: 0.16, comb: 0.9, flow: 0.9, energy: 0.9, scan: 0 },
  awaiting_approval: { stand: 0.14, comb: 0.25, flow: 0.1, energy: 0.5, scan: 0 },
  executing: { stand: 0.16, comb: 0.4, flow: 0.7, energy: 0.85, scan: 0 },
  verifying: { stand: 0.1, comb: 0.7, flow: 0.35, energy: 0.8, scan: 1 },
  completed: { stand: 0.12, comb: 0.15, flow: 0.2, energy: 0.7, scan: 0 },
  failed: { stand: 0.05, comb: 0, flow: 0.06, energy: 0.32, scan: 0 },
}

/** In sRGB, as a stylesheet writes them. The scene converts them to linear light. */
export type Rgb = readonly [number, number, number]
export const CYAN: Rgb = [0.255, 0.894, 0.957]
const BLUE: Rgb = [0.357, 0.616, 1]
const AMBER: Rgb = [1, 0.722, 0.302]
const RED: Rgb = [1, 0.478, 0.42]
const STEEL: Rgb = [0.42, 0.52, 0.58]

/** The light of the core: amber while it waits for you, red when it could not finish. */
export const MOODS: Partial<Record<Phase, { hot: Rgb; cool: Rgb }>> = {
  awaiting_approval: { hot: AMBER, cool: [0.85, 0.36, 0.12] },
  failed: { hot: RED, cool: [0.5, 0.12, 0.16] },
}
export const CALM = { hot: CYAN, cool: [0.2, 0.42, 1] as Rgb }
/** The paths the steps of a plan move on, and the lines between them: there, and never in the way. */
export const ORBIT: Rgb = [0.561, 0.706, 0.784]
/** The threads near the sun, while all is well. A mood of its own colours them as it colours the rest. */
export const EMBER: Rgb = [1, 0.62, 0.2]

/** A step's colour, and how strongly it draws the sparks towards itself. */
export const LOOKS: Record<StepState, { colour: Rgb; pull: number; css: string }> = {
  pending: { colour: STEEL, pull: 0.08, css: 'var(--color-line-strong)' },
  waiting: { colour: AMBER, pull: 0.6, css: 'var(--color-amber)' },
  running: { colour: CYAN, pull: 1, css: 'var(--color-cyan)' },
  verifying: { colour: BLUE, pull: 0.75, css: 'var(--color-blue)' },
  done: { colour: CYAN, pull: 0.16, css: 'var(--color-cyan)' },
  already: { colour: CYAN, pull: 0.16, css: 'var(--color-cyan)' },
  failed: { colour: RED, pull: 0.55, css: 'var(--color-red)' },
  refused: { colour: STEEL, pull: 0.04, css: 'var(--color-faint)' },
  blocked: { colour: STEEL, pull: 0.04, css: 'var(--color-faint)' },
  cancelled: { colour: STEEL, pull: 0.04, css: 'var(--color-faint)' },
  undone: { colour: STEEL, pull: 0.04, css: 'var(--color-faint)' },
}

export const MAX_SATELLITES = 12

export interface Satellite {
  id: string
  number: number
  title: string
  state: StepState
  /** Steps that need others move on a wider orbit. */
  orbit: number
  angle: number
  needs: number[]
}

export function satellites(plan: Plan | null | undefined): Satellite[] {
  if (!plan) return []
  const steps = plan.steps.slice(0, MAX_SATELLITES)
  const depth = new Map<string, number>()
  const level = (step: Step): number => {
    const known = depth.get(step.id)
    if (known !== undefined) return known
    depth.set(step.id, 0)
    const before = step.needs.map((id) => steps.find((other) => other.id === id)).filter((other) => other !== undefined)
    const own = before.length ? 1 + Math.max(...before.map(level)) : 0
    depth.set(step.id, own)
    return own
  }
  const levels = steps.map(level)
  return steps.map((step, index) => ({
    id: step.id,
    number: index + 1,
    title: step.title,
    state: step.state,
    orbit: Math.min(levels[index] ?? 0, 3),
    // The golden angle keeps neighbours apart however many there are.
    angle: index * 2.399963 + 0.6,
    needs: step.needs.map((id) => steps.findIndex((other) => other.id === id)).filter((found) => found >= 0),
  }))
}

const SETTLED = new Set<StepState>(['done', 'already'])

/** The share of steps that are finished. A step that still runs counts for nothing: anything else would be a guess. */
export const progress = (plan: Plan | null | undefined): number =>
  plan?.steps.length ? plan.steps.filter((step) => SETTLED.has(step.state)).length / plan.steps.length : 0

/** The position of a satellite, around a core of radius 1. */
export function onOrbit(satellite: Pick<Satellite, 'orbit' | 'angle'>, time: number): [number, number, number] {
  const radius = 1.52 + satellite.orbit * 0.17
  const turn = satellite.angle + time * (0.11 - satellite.orbit * 0.018)
  const tilt = 0.32 + satellite.orbit * 0.34
  const lean = satellite.orbit * 1.1 + 0.25
  const x = Math.cos(turn) * radius
  const y = Math.sin(turn) * radius
  // Tilted away from the viewer, then leaned to one side, so orbits cross instead of stacking.
  const flat = y * Math.sin(tilt)
  return [x * Math.cos(lean) - flat * Math.sin(lean), x * Math.sin(lean) + flat * Math.cos(lean), y * Math.cos(tilt)]
}

/** `nodes` is how many meet on the wide shell of the web. Threads come to about ten times as many short pieces. */
export const PRESETS = {
  eco: { sparks: 1800, nodes: 90, density: 1, resting: 20, working: 30 },
  balanced: { sparks: 4200, nodes: 150, density: 1.5, resting: 30, working: 60 },
  high: { sparks: 8000, nodes: 220, density: 2, resting: 60, working: 60 },
} as const
export type Preset = keyof typeof PRESETS
