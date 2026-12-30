import type { Phase, Plan, Step, StepState } from '@/lib/types'

/**
 * What the core looks like in each phase. Every number here is reached smoothly by the scene, and
 * every phase comes from the service: nothing moves without a cause.
 */
export interface Pose {
  /** How far the net opens. */
  stand: number
  /** 0 is a loose drift. Towards 1 the net draws together, winds itself up, and thoughts run through it. */
  comb: number
  /** How fast everything moves. */
  flow: number
  /** How brightly the heart and the net burn. */
  energy: number
  /** A sheet of light that walks through the net while something is checked. */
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
/** While all is well: the light of the heart and the great knots, and the blue of the net around them. */
export const CALM = { hot: [0.71, 0.69, 1] as Rgb, cool: [0.35, 0.41, 0.95] as Rgb }
/** Gold is for one thing only: what the user chose to keep. */
export const GOLD: Rgb = [1, 0.7, 0.32]

/** A step's colour, and how strongly it lights the part of the net it stands in. */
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
  /** Steps that need others stand further out. */
  orbit: number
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
    needs: step.needs.map((id) => steps.findIndex((other) => other.id === id)).filter((found) => found >= 0),
  }))
}

const SETTLED = new Set<StepState>(['done', 'already'])

/** The share of steps that are finished. A step that still runs counts for nothing: anything else would be a guess. */
export const progress = (plan: Plan | null | undefined): number =>
  plan?.steps.length ? plan.steps.filter((step) => SETTLED.has(step.state)).length / plan.steps.length : 0

/**
 * Where a step stands: clockwise around the core, the first one up on the left. The net turns behind them and
 * they stay, so that their numbers can be read and pressed.
 */
export function seat({ number, orbit }: Pick<Satellite, 'number' | 'orbit'>, count: number): [number, number, number] {
  const turn = Math.PI * 0.75 - ((number - 1) / Math.max(1, count)) * Math.PI * 2
  const far = 1.32 + orbit * 0.06
  return [Math.cos(turn) * far * 1.08, Math.sin(turn) * far * 0.96, 0.35]
}

/** With the smaller net the core changes its look, so that step takes more to be sure of. */
const LAST = { enough: 24, over: 10_000 } as const

/**
 * `small` is for a core the size of a word: few nodes, and a heart that can be seen from across the room. `resting` and
 * `working` are pictures a second, and `lag` is when the computer cannot keep up with it (`pace.ts`).
 *
 * `steady` is the same picture as `balanced` with fewer points to it and half as often: for a graphics card that has to work
 * for this more than it should.
 */
export const PRESETS = {
  small: { nodes: 240, dust: 0, density: 2, resting: 20, working: 40, lag: LAST },
  balanced: { nodes: 2800, dust: 1400, density: 1.5, resting: 30, working: 60, lag: { enough: 40, over: 3000 } },
  steady: { nodes: 2800, dust: 1400, density: 1, resting: 24, working: 30, lag: LAST },
  eco: { nodes: 1400, dust: 500, density: 1, resting: 20, working: 30, lag: LAST },
  least: { nodes: 1400, dust: 0, density: 0.75, resting: 10, working: 20, lag: LAST },
} as const
export type Preset = keyof typeof PRESETS
/** What a computer takes that cannot keep up. The last ones have nothing below them. */
export const LESS: Partial<Record<Preset, Preset>> = { balanced: 'steady', steady: 'eco', eco: 'least' }

/** Of every second, how many milliseconds the core may take of the graphics card, while a voice moves it and while it rests. */
const SHARE = { working: 250, resting: 120 } as const

/** Whether the card works too much for this core, when one picture takes so many milliseconds of it. */
export const costly = (preset: Preset, each: number): boolean =>
  each * PRESETS[preset].working > SHARE.working || each * PRESETS[preset].resting > SHARE.resting
