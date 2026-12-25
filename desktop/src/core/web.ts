/**
 * The nerves of the core: nodes on three shells around the sun, joined by threads. A thin hull, a wide cool
 * shell, a warm one close to the sun, threads from one to the next, and a few that reach the sun itself.
 *
 * Nothing here is random: the same count gives the same web on every start, so the core is recognisable.
 * Where the threads light up, and how, is decided elsewhere, from what NEXUS really hears, says and does.
 */

export type Point = readonly [number, number, number]

export interface Node {
  at: Point
  /** 0 on the wide shell, 1 close to the sun. */
  warm: number
  seed: number
  /** A few nodes near the sun are large: many threads meet there. */
  large: boolean
}

export interface Thread {
  from: Point
  to: Point
  warm: number
  seed: number
  /** Straight pieces it is drawn with. A long thread needs more of them to follow the sphere. */
  pieces: number
  /** How far its middle lifts off the straight way, as a share of its radius. */
  bulge: number
}

export interface Web {
  nodes: Node[]
  threads: Thread[]
}

export const HULL = 1.2
export const WIDE = 0.94
export const NEAR = 0.54
const SUN = 0.32
/** How many large nodes stand around the sun. */
const LARGE = 7
const GOLDEN = Math.PI * (3 - Math.sqrt(5))

const chance = (index: number, salt: number): number => Math.abs((Math.sin(index * 127.1 + salt * 311.7) * 43758.5453) % 1)
const scaled = ([x, y, z]: Point, by: number): Point => [x * by, y * by, z * by]
const size = ([x, y, z]: Point): number => Math.hypot(x, y, z)
const dot = (a: Point, b: Point): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
/** How far apart two points are as seen from the sun, from 1 (the same direction) to -1 (opposite). */
const facing = (a: Point, b: Point): number => dot(a, b) / (size(a) * size(b))

/** Points spread evenly over a sphere, each moved a little so no pattern shows. */
function shell(count: number, radius: number, salt: number): Point[] {
  const spacing = Math.sqrt((4 * Math.PI) / count)
  return Array.from({ length: count }, (_, index) => {
    const y = Math.max(-1, Math.min(1, 1 - (2 * (index + 0.5)) / count + (chance(index, salt) - 0.5) * spacing * 0.9))
    const turn = index * GOLDEN + (chance(index, salt + 1) - 0.5) * spacing * 0.9
    const ring = Math.sqrt(1 - y * y)
    const reach = radius * (0.95 + chance(index, salt + 2) * 0.1)
    return [Math.cos(turn) * ring * reach, y * reach, Math.sin(turn) * ring * reach] as const
  })
}

/** The nearest points to one of them, nearest first. */
function neighbours(points: Point[], index: number, count: number): number[] {
  const own = points[index]!
  return points
    .map((point, other) => ({ other, near: other === index ? -2 : facing(own, point) }))
    .sort((a, b) => b.near - a.near)
    .slice(0, count)
    .map(({ other }) => other)
}

/** A point on a thread: it follows the sphere between its two ends, and lifts a little in the middle. */
export function along({ from, to, bulge }: Pick<Thread, 'from' | 'to' | 'bulge'>, share: number): Point {
  const a = size(from)
  const b = size(to)
  const middle: Point = [
    (from[0] / a) * (1 - share) + (to[0] / b) * share,
    (from[1] / a) * (1 - share) + (to[1] / b) * share,
    (from[2] / a) * (1 - share) + (to[2] / b) * share,
  ]
  const reach = (a * (1 - share) + b * share) * (1 + bulge * Math.sin(Math.PI * share))
  // Two ends on opposite sides of the sun have no way around it: such threads are never made.
  return scaled(middle, reach / Math.max(1e-6, size(middle)))
}

/** `count` nodes on the wide shell, about half as many on the hull, and as many again near the sun. */
export function weave(count: number): Web {
  const wide = shell(count, WIDE, 11)
  const hull = shell(Math.max(12, Math.round(count * 0.5)), HULL, 17)
  const near = shell(Math.max(LARGE * 2, Math.round(count * 0.5)), NEAR, 23)
  // A shell is listed from its top to its bottom, so every so-manieth point stands somewhere else around the sun.
  const large = Array.from({ length: LARGE }, (_, place) => Math.floor(((place + 0.5) * near.length) / LARGE))
  const threads: Thread[] = []
  const joined = new Set<string>()
  // Two nodes are joined once, whichever of them asks for it and for whatever reason.
  const join = (from: Point, to: Point, warm: number, pieces: number, bulge = 0): void => {
    const key = [from.join(), to.join()].sort().join('>')
    if (from === to || joined.has(key)) return
    joined.add(key)
    threads.push({ from, to, warm, seed: chance(threads.length, 5), pieces, bulge })
  }
  const mesh = (points: Point[], warm: number, pieces: number): void =>
    points.forEach((point, index) => {
      for (const other of neighbours(points, index, 3)) join(point, points[other]!, warm, pieces)
    })

  // Long threads sweep over a shell and cross each other, which is what makes it a web and not a net.
  const sweep = (points: Point[], every: number, salt: number): void => {
    for (let index = 0; index < points.length; index += every) {
      const other = Math.floor(chance(index, salt) * points.length)
      const apart = facing(points[index]!, points[other]!)
      if (apart < 0.7 && apart > -0.8) join(points[index]!, points[other]!, 0, 14, 0.04)
    }
  }
  mesh(wide, 0, 3)
  sweep(wide, 1, 31)
  sweep(wide, 2, 37)
  // The hull is all long threads: a cage, drawn thin.
  sweep(hull, 1, 53)
  sweep(hull, 1, 59)
  hull.forEach((point, index) => {
    if (chance(index, 61) < 0.5) {
      const below = wide.reduce((best, other, at) => (facing(point, other) > facing(point, wide[best]!) ? at : best), 0)
      join(point, wide[below]!, 0, 3)
    }
  })
  mesh(near, 1, 3)
  near.forEach((point, index) => {
    // Outwards, to the node of the wide shell that is straight above it.
    if (chance(index, 41) < 0.6) {
      const above = wide.reduce((best, other, at) => (facing(point, other) > facing(point, wide[best]!) ? at : best), 0)
      join(wide[above]!, point, 0.5, 5)
    }
    // And inwards, to the sun. Every large node has such a thread.
    if (large.includes(index) || chance(index, 43) < 0.5) join(point, scaled(point, SUN / size(point)), 1, 2)
  })
  // The large nodes hold the warm shell together: each is joined to the two nearest of its kind.
  const hubs = large.map((index) => near[index]!)
  hubs.forEach((hub, index) => {
    for (const other of neighbours(hubs, index, 2)) join(hub, hubs[other]!, 1, 10, 0.03)
  })

  return {
    nodes: [
      ...wide.map((at, index) => ({ at, warm: 0, seed: chance(index, 7), large: false })),
      ...hull.map((at, index) => ({ at, warm: 0, seed: chance(index, 8), large: false })),
      ...near.map((at, index) => ({ at, warm: 1, seed: chance(index, 9), large: large.includes(index) })),
    ],
    threads,
  }
}
