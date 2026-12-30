import { memo, type RefObject, useEffect, useMemo, useRef, useState } from 'react'
import { cx } from '@/components/ui'
import { bytes, percent, sentence } from '@/lib/format'
import type { Mark, Vitals } from '@/lib/types'
import { open, useStore } from '@/state/store'

/** The band with the hours, what stands around it, and where the words beside it begin. In pixels from the inner circle. */
const BAND = 11
const NUMERALS = BAND + 16
const WORDS = BAND + 62
/** The core fills a circle of this share of its picture, and the dial stands around that. */
const SHARE = 0.94
/** Room for a name beside the dial: so much is needed, and so much is taken. */
const COLUMN = 112
const WIDEST = 184
/** And from one name to the next. */
const APART = 46
/** So many names stand beside it. The others are marks on the band. */
const NAMED = 6
/** How far down the names go. */
const LOWEST = 0.74
/** Over how many pixels the night behind the words begins. */
const FADE = 88
/** From this share on, a computer has too much to do. */
const FULL = 90

/** Where an hour stands, in degrees from the top: noon is on top, as the sun is, and midnight below. */
export const turnOf = (hours: number): number => ((hours - 12) / 24) * 360
const hoursOf = (moment: Date): number => moment.getHours() + moment.getMinutes() / 60

type Point = readonly [number, number]
const at = (radius: number, turn: number): Point => [radius * Math.sin((turn * Math.PI) / 180), -radius * Math.cos((turn * Math.PI) / 180)]
const spot = ([x, y]: Point): string => `${x.toFixed(1)} ${y.toFixed(1)}`
/** An arc from one place to another, clockwise. */
const arc = (radius: number, from: number, to: number): string =>
  `M${spot(at(radius, from))}A${radius.toFixed(1)} ${radius.toFixed(1)} 0 ${to - from > 180 ? 1 : 0} 1 ${spot(at(radius, to))}`

/** How large an element is, as it is laid out. */
export function useBox(element: RefObject<HTMLElement | null>): { width: number; height: number } {
  const [box, setBox] = useState({ width: 0, height: 0 })
  useEffect(() => {
    const seen = element.current
    if (!seen) return
    const watch = new ResizeObserver(() => setBox({ width: seen.offsetWidth, height: seen.offsetHeight }))
    watch.observe(seen)
    return () => watch.disconnect()
  }, [element])
  return box
}

/** The moment, anew with every minute. */
export function useMinute(): Date {
  const [moment, setMoment] = useState(() => new Date())
  useEffect(() => {
    const next = setTimeout(() => setMoment(new Date()), 60_000 - (Date.now() % 60_000) + 50)
    return () => clearTimeout(next)
  }, [moment])
  return moment
}

const clock = (moment: Date): string => moment.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })

/** The time in figures, at the leaf that points to it. It stands on its own ground, so that a line may pass behind it. */
function Hour({ radius, turn, moment }: { radius: number; turn: number; moment: Date }) {
  const [x, y] = at(radius + BAND + 14, turn)
  const anchor = x > radius * 0.3 ? 'start' : x < -radius * 0.3 ? 'end' : 'middle'
  return <text x={x} y={y} textAnchor={anchor} dominantBaseline="central" paintOrder="stroke" strokeWidth={8} strokeLinejoin="round" className="num fill-ink stroke-void" style={{ fontSize: 12.5 }}>{clock(moment)}</text>
}

/** The number the time in figures would stand on: the nearest one, up to half an hour away. */
const covered = (moment: Date): number => {
  const hours = hoursOf(moment)
  const nearest = Math.round(hours / 3)
  return Math.abs(hours - nearest * 3) < 0.75 ? nearest % 8 : -1
}

/** Two circles with a line for every quarter of an hour between them, and a number at every third hour. It never moves. The
 * time in figures stands where a number would be under it. */
const Limb = memo(function Limb({ radius, under }: { radius: number; under: number }) {
  const lines = useMemo(() => {
    const quarter = (index: number): string => {
      const long = index % 12 === 0 ? BAND + 5 : index % 4 === 0 ? BAND : 4
      return `M${spot(at(radius + BAND - Math.min(long, BAND), index * 3.75))}L${spot(at(radius + Math.max(BAND, long), index * 3.75))}`
    }
    return Array.from({ length: 96 }, (_, index) => quarter(index)).join('')
  }, [radius])
  return (
    <g>
      <circle r={radius} className="fill-none stroke-line" />
      <circle r={radius + BAND} className="fill-none stroke-line-strong" />
      <path d={lines} className="fill-none stroke-line-strong" />
      {Array.from({ length: 8 }, (_, index) => {
        const [x, y] = at(radius + NUMERALS, turnOf(index * 3))
        return index !== under && <text key={index} x={x} y={y} textAnchor="middle" dominantBaseline="central" className="num fill-faint" style={{ fontSize: 11 }}>{String(index * 3).padStart(2, '0')}</text>
      })}
    </g>
  )
})

/** A slim leaf across the band, as the stars of an astrolabe have. */
const Leaf = ({ radius, turn, inward, wide, className }: { radius: number; turn: number; inward: number; wide: number; className: string }) => (
  <path d={`M0 ${-(radius - inward)}L${wide} ${-(radius + BAND * 0.6)}L0 ${-(radius + BAND + 7)}L${-wide} ${-(radius + BAND * 0.6)}Z`} transform={`rotate(${turn})`} className={className} />
)

interface Named { mark: Mark; turn: number; right: boolean; y: number }

/** The next marks with their names, each at the height of its place on the band or a little below the one above it. */
export function named(marks: readonly Mark[], radius: number, low: number): Named[] {
  const found = marks.slice(0, NAMED).map((mark): Named => {
    const turn = turnOf(hoursOf(new Date(mark.at)))
    const [x, y] = at(radius + BAND, turn)
    return { mark, turn, right: x >= 0, y: Math.max(-radius * 0.9, Math.min(low, y)) }
  })
  for (const right of [true, false]) {
    const side = found.filter((one) => one.right === right).sort((one, other) => one.y - other.y)
    side.forEach((one, index) => index && (one.y = Math.max(one.y, side[index - 1]!.y + APART)))
    // The last one may have been pushed too far down, and pushes back.
    side.reverse().forEach((one, index) => (one.y = Math.min(one.y, index ? side[index - 1]!.y - APART : low)))
  }
  return found
}

/** From a place on the band to the words beside it, in one bend. */
const lead = (from: Point, radius: number, right: boolean, y: number): string => {
  const side = right ? 1 : -1
  return `M${spot(from)}L${side * (radius + WORDS - 24)} ${y.toFixed(1)}H${side * (radius + WORDS - 8)}`
}

/** Where the two readings begin and end, on the left. On the right it is the same in a mirror. */
const LOW = 212
const HIGH = 258
/** How far down the words for them stand: at the height of the line to write on. */
const FOOT = 0.99

/** How much of the computer is at work, on the inner side of the band: from below upwards, and first the part of NEXUS. */
function Load({ radius, right, value, own = 0 }: { radius: number; right: boolean; value: number; own?: number }) {
  const [low, high] = right ? [360 - LOW, 360 - HIGH] : [LOW, HIGH]
  const until = (share: number): number => low + ((high - low) * Math.max(0, Math.min(100, share))) / 100
  const part = (from: number, to: number): string => (right ? arc(radius - 8, to, from) : arc(radius - 8, from, to))
  return (
    <g className="fill-none" strokeWidth={3}>
      <path d={part(low, high)} className="stroke-line" />
      {value > 0.5 && <path d={part(low, until(value))} className={value >= FULL ? 'stroke-amber' : 'stroke-faint'} />}
      {own > 0.5 && <path d={part(low, until(own))} className="stroke-accent" />}
    </g>
  )
}

/** The same in words, which lead to the machine screen. */
function Readings({ vitals, radius, middle, room }: { vitals: Vitals; radius: number; middle: number; room: number }) {
  const busy = vitals.cpu >= FULL
  return (
    <button
      type="button"
      onClick={() => open('machine')}
      aria-label="Open the machine screen"
      className="press pointer-events-auto absolute -translate-y-1/2 rounded-row text-right text-note text-soft hover:text-ink"
      style={{ right: `calc(50% + ${radius + WORDS}px)`, top: middle + radius * FOOT, width: room }}
    >
      <span className="block">Processor <span className={cx('num', busy ? 'text-amber' : 'text-ink')}>{percent(vitals.cpu)}</span></span>
      {vitals.own != null && <span className="block text-faint">NEXUS <span className="num text-accent">{percent(vitals.own)}</span></span>}
    </button>
  )
}

function Memory({ vitals, radius, middle, room }: { vitals: Vitals; radius: number; middle: number; room: number }) {
  return (
    <p className="absolute -translate-y-1/2 text-note text-soft" style={{ left: `calc(50% + ${radius + WORDS}px)`, top: middle + radius * FOOT, width: room }}>
      <span className="block">Memory <span className={cx('num', vitals.memory >= FULL ? 'text-amber' : 'text-ink')}>{percent(vitals.memory)}</span></span>
      <span className="block text-faint"><span className="num">{bytes(vitals.memory_total - vitals.memory_used)}</span> free{vitals.battery !== null && <>, battery <span className="num">{percent(vitals.battery)}</span></>}</span>
    </p>
  )
}

/**
 * The instrument the core stands in: an astrolabe for one day. The band has the hours, with noon on top. One leaf is the
 * moment, the others are what stands in the next twenty-four hours, by their names. Inside of it, how much of the computer
 * is at work and how much of that is NEXUS. Every line of it can be read. It is drawn once, and moves with the minute.
 * `words` is how far up the words below reach into it: night comes up behind them.
 */
export function Dial({ marks, moment, bare = false, words = 0 }: { marks: readonly Mark[]; moment: Date; bare?: boolean; words?: number }) {
  const stage = useRef<HTMLDivElement>(null)
  const { width, height } = useBox(stage)
  const vitals = useStore((state) => state.vitals.at(-1))
  const half = Math.min(width, height) / 2
  const radius = Math.round(Math.min(half * SHARE - BAND, half - NUMERALS - 7))
  const now = turnOf(hoursOf(moment))
  const room = Math.min(WIDEST, width / 2 - radius - WORDS - 8)
  const roomy = !bare && room >= COLUMN
  const names = useMemo(() => (roomy ? named(marks, radius, radius * LOWEST) : []), [roomy, marks, radius])
  return (
    <div ref={stage} className="pointer-events-none absolute inset-0" data-dial={roomy ? 'named' : 'bare'}>
      {radius > 120 && (
        <>
          <svg className="absolute inset-0 size-full" aria-hidden>
            <g style={{ transform: 'translate(50%, 50%)' }}>
              <Limb radius={radius} under={covered(moment)} />
              <path d={arc(radius, -180, Math.max(now, -179.9))} className="fill-none stroke-faint/70" />
              {vitals && <Load radius={radius} right={false} value={vitals.cpu} own={vitals.own ?? 0} />}
              {vitals && <Load radius={radius} right value={vitals.memory} />}
              {names.map(({ mark, turn, right, y }) => <path key={`${mark.at}${mark.title}`} d={lead(at(radius + BAND + 8, turn), radius, right, y)} className="fill-none stroke-brass/40" />)}
              {marks.map((mark) => <Leaf key={`${mark.at}${mark.title}`} radius={radius} turn={turnOf(hoursOf(new Date(mark.at)))} inward={-2} wide={2.6} className="fill-brass" />)}
              <Leaf radius={radius} turn={now} inward={12} wide={2.8} className="fill-ink" />
              <Hour radius={radius} turn={now} moment={moment} />
              {roomy && vitals && [false, true].map((right) => <path key={String(right)} d={lead(at(radius - 8, right ? 360 - LOW : LOW), radius, right, radius * FOOT)} className="fill-none stroke-line-strong" />)}
            </g>
          </svg>
          <div
            className="absolute top-full left-1/2 h-full bg-void transition-transform duration-(--move)"
            style={{
              width: 2 * (radius + WORDS),
              transform: `translate(-50%, ${words > 0 ? -(words + FADE) : 0}px)`,
              maskImage: `linear-gradient(to bottom, transparent, rgb(0 0 0 / 0.9) ${FADE}px, #000 ${2 * FADE}px), linear-gradient(to right, transparent, #000 18%, #000 82%, transparent)`,
              maskComposite: 'intersect',
            }}
            aria-hidden
          />
          {names.length > 0 && (
            <ul aria-label="The next twenty-four hours">
              {names.map(({ mark, right, y }) => (
                <li
                  key={`${mark.at}${mark.title}`}
                  className={cx('absolute -translate-y-1/2 text-note', right ? 'text-left' : 'text-right')}
                  style={{ [right ? 'left' : 'right']: `calc(50% + ${radius + WORDS}px)`, top: height / 2 + y, width: room }}
                >
                  <span className="num block text-brass">{clock(new Date(mark.at))}</span>
                  <span className="line-clamp-2 text-ink">{sentence(mark.title)}</span>
                </li>
              ))}
            </ul>
          )}
          {roomy && vitals && <Readings vitals={vitals} radius={radius} middle={height / 2} room={room} />}
          {roomy && vitals && <Memory vitals={vitals} radius={radius} middle={height / 2} room={room} />}
        </>
      )}
    </div>
  )
}
