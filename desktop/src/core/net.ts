export type Point = readonly [number, number, number]

/** Where the heart of the core ends and the nerves begin. */
export const HEART = 0.31
/** No node stands further out than this. Only the feelers do. */
export const RIM = 1.75
export const MOST_MEMORIES = 40

export interface Node {
  at: Point
  seed: number
  /** 0 is a plain node, up to 1 many threads meet, above 1 a nerve ends here. */
  rank: number
  /** How many threads lie between this node and the heart, and between it and three places on the rim. */
  hops: readonly [number, number, number, number]
  /** The memory that would be shown here, or -1. */
  memory: number
}

export interface Thread {
  from: number
  to: number
  seed: number
  /** One end is nearer to the heart than the other, so a word can travel along it. */
  leads: boolean
}

/** A nerve joins the heart to a knot, a bridge two knots, and a feeler reaches out into the dark. */
export type Kind = 'nerve' | 'bridge' | 'feeler'

/** One short straight part of a curve. `start` and `end` say how far it is from the heart, `t` how far along the curve. */
export interface Piece { from: Point; to: Point; start: number; end: number; t: readonly [number, number]; seed: number; kind: Kind }

export interface Net {
  /** The first node is the heart itself. */
  nodes: Node[]
  threads: Thread[]
  curves: Piece[]
  /** The way from the heart to each memory, over nodes that are really joined. */
  trails: number[][]
}

/** A repeatable chance, so that the core is the same on every start. */
export function chance(seed: number): () => number {
  let state = seed
  return () => {
    state = (state + 0x6d2b79f5) | 0
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state)
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296
  }
}

export const reach = ([x, y, z]: Point): number => Math.hypot(x, y, z)
const scale = ([x, y, z]: Point, by: number): Point => [x * by, y * by, z * by]
const unit = (point: Point): Point => scale(point, 1 / (reach(point) || 1))
const apart = (a: Point, b: Point): number => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])

const GOLDEN = Math.PI * (3 - Math.sqrt(5))
/** Places spread evenly over a sphere. */
export function around(index: number, count: number): Point {
  const y = 1 - (2 * (index + 0.5)) / count
  const ring = Math.sqrt(1 - y * y)
  return [Math.cos(index * GOLDEN) * ring, y, Math.sin(index * GOLDEN) * ring]
}

/** Joins every place to its nearest neighbours, each pair once. */
export function join(places: readonly Point[], howMany: (index: number) => number, far: number): [number, number][] {
  const cells = new Map<string, number[]>()
  const cell = (value: number): number => Math.floor(value / far)
  places.forEach(([x, y, z], index) => {
    const name = `${cell(x)},${cell(y)},${cell(z)}`
    const there = cells.get(name)
    if (there) there.push(index)
    else cells.set(name, [index])
  })
  const seen = new Set<number>()
  const pairs: [number, number][] = []
  places.forEach((place, index) => {
    const near: [number, number][] = []
    for (let x = -1; x <= 1; x += 1)
      for (let y = -1; y <= 1; y += 1)
        for (let z = -1; z <= 1; z += 1)
          for (const other of cells.get(`${cell(place[0]) + x},${cell(place[1]) + y},${cell(place[2]) + z}`) ?? []) {
            const distance = apart(place, places[other]!)
            if (other !== index && distance < far) near.push([distance, other])
          }
    near.sort((a, b) => a[0] - b[0])
    for (const [, other] of near.slice(0, howMany(index))) {
      const name = Math.min(index, other) * places.length + Math.max(index, other)
      if (seen.has(name)) continue
      seen.add(name)
      pairs.push([index, other])
    }
  })
  return pairs
}

/** The distance of every node from one of them, counted in threads, and the neighbour that lies on the way back. */
function walk(count: number, pairs: readonly (readonly [number, number])[], source: number): { hops: number[]; back: number[] } {
  const next = Array.from({ length: count }, (): number[] => [])
  for (const [a, b] of pairs) {
    next[a]!.push(b)
    next[b]!.push(a)
  }
  const hops = new Array<number>(count).fill(-1)
  const back = new Array<number>(count).fill(-1)
  hops[source] = 0
  let edge = [source]
  let most = 0
  while (edge.length) {
    const found: number[] = []
    for (const node of edge)
      for (const other of next[node]!) {
        if (hops[other] !== -1) continue
        most = hops[other] = hops[node]! + 1
        back[other] = node
        found.push(other)
      }
    edge = found
  }
  return { hops: hops.map((value) => (value < 0 ? most + 4 : value)), back }
}

/**
 * The net of the core: a heart, strong nerves from it to the great knots, and thousands of nodes that stand
 * thicker around those knots and along those nerves than between them. That difference is what gives it a build.
 */
export function weave(count: number): Net {
  const next = chance(11)
  const bell = (): number => (next() + next() + next() + next() - 2) / 1.15
  const somewhere = (): Point => unit([bell(), bell(), bell()])
  const near = ([x, y, z]: Point, by: number): Point => [x + bell() * by, y + bell() * by, z + bell() * by]
  // The outline is not a ball: it bulges a little in nine places.
  const lobes = Array.from({ length: 9 }, () => ({ at: somewhere(), by: 0.08 + next() * 0.2 }))
  const rim = (way: Point): number =>
    1.27 + lobes.reduce((sum, { at, by }) => sum + by * Math.max(0, way[0] * at[0] + way[1] * at[1] + way[2] * at[2]) ** 6, 0)

  const small = count < 600
  const many = small ? 14 : 26
  const knots = Array.from({ length: many }, (_, index) => {
    const way = unit(near(around(index, many), 0.16))
    return scale(way, rim(way) * (0.56 + 0.4 * next()))
  })

  const curves: Piece[] = []
  const along: Point[] = []
  const curve = (from: Point, to: Point, bend: number, late: number, kind: Kind, pieces: number): void => {
    const seed = next()
    const side = somewhere()
    let before = from
    let gone = late
    for (let index = 1; index <= pieces; index += 1) {
      const t = index / pieces
      const lift = Math.sin(t * Math.PI) * bend
      const curl = lift * 0.35 * Math.sin(t * Math.PI * 2 + seed * 6)
      const at = ([0, 1, 2] as const).map((axis) => from[axis] + (to[axis] - from[axis]) * t + side[axis] * lift + side[((axis + 1) % 3) as 0 | 1 | 2] * curl) as unknown as Point
      const end = gone + apart(before, at)
      curves.push({ from: before, to: at, start: gone, end, t: [(index - 1) / pieces, t], seed, kind })
      if (kind !== 'feeler') along.push(at)
      before = at
      gone = end
    }
  }
  const smooth = small ? 10 : 26
  for (const knot of knots) curve(scale(unit(knot), HEART), knot, 0.16 + next() * 0.14, 0, 'nerve', smooth)
  if (!small) for (const [a, b] of join(knots, () => 2, 1.1)) curve(knots[a]!, knots[b]!, 0.1 + next() * 0.12, reach(knots[a]!), 'bridge', smooth)

  const places: Point[] = [[0, 0, 0]]
  while (places.length < count - knots.length) {
    const pick = next()
    let at: Point
    if (pick < 0.22) at = near(knots[Math.floor(next() * knots.length)]!, 0.19)
    else if (pick < 0.36) at = near(along[Math.floor(next() * along.length)]!, 0.07)
    else {
      const way = somewhere()
      at = scale(way, rim(way) * (0.3 + 0.7 * next() ** 0.6))
    }
    if (reach(at) > HEART + 0.12 && reach(at) < RIM) places.push(at)
  }
  const plain = places.length
  places.push(...knots)
  const ranks = places.map((_, index) => (index >= plain ? 1.5 : index && next() < 0.07 ? 0.4 + next() * 0.6 : 0))

  // Fewer nodes stand further apart, so their threads may be longer.
  const far = 0.33 * Math.cbrt(3300 / count)
  const pairs = join(places, (index) => (index === 0 ? 0 : ranks[index]! > 0 ? 7 : 2 + Number(next() < 0.6)), far)
  // The heart holds on to the nodes that stand nearest to it.
  const inner = places.map((at, index) => ({ index, by: reach(at) })).slice(1).sort((a, b) => a.by - b.by).slice(0, small ? 10 : 22)
  for (const { index } of inner) pairs.push([0, index])

  const outermost = (way: Point): number =>
    places.reduce((best, at, index) => (at[0] * way[0] + at[1] * way[1] + at[2] * way[2] > places[best]![0] * way[0] + places[best]![1] * way[1] + places[best]![2] * way[2] ? index : best), 0)
  const home = walk(places.length, pairs, 0)
  const others = ([[-1, 0.4, 0.5], [0.8, 0.8, 0.3], [0.3, -1, 0.6]] as const).map((way) => walk(places.length, pairs, outermost(way)).hops)

  // Memories stand well apart from each other, so that each can be seen.
  const memories: number[] = []
  for (let tries = 0; !small && tries < 4000 && memories.length < MOST_MEMORIES; tries += 1) {
    const index = 1 + Math.floor(next() * (plain - 1))
    const at = places[index]!
    if (home.back[index] === -1 || reach(at) < 0.6 || reach(at) > 1.35) continue
    if (memories.every((other) => apart(places[other]!, at) > 0.28)) memories.push(index)
  }
  const trails = memories.map((memory) => {
    const trail = [memory]
    while (trail[0] !== 0) trail.unshift(home.back[trail[0]!]!)
    return trail
  })

  // Feelers: long, thin, and moving slowly in the dark. A voice arrives over them before it is in the net.
  for (let index = 0; !small && index < 46; index += 1) {
    const way = unit(near(around(index, 46), 0.22))
    const out = unit(near(way, 0.34))
    const long = rim(way) + 0.45 + next() * 1.15
    curve(scale(way, rim(way) * 0.86), [out[0] * long * 1.28, out[1] * long * 0.92, out[2] * long * 0.8], 0.14 + next() * 0.22, rim(way) * 0.86, 'feeler', 22)
  }

  return {
    nodes: places.map((at, index) => ({
      at,
      seed: next(),
      rank: ranks[index]!,
      hops: [home.hops[index]!, others[0]![index]!, others[1]![index]!, others[2]![index]!],
      memory: memories.indexOf(index),
    })),
    threads: pairs.map(([from, to]) => ({ from, to, seed: next(), leads: home.hops[from] !== home.hops[to] })),
    curves,
    trails,
  }
}
