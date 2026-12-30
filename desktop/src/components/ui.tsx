import { type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, useEffect, useId, useRef } from 'react'
import { type LucideIcon, RotateCw, TriangleAlert } from 'lucide-react'
import type { Risk } from '@/lib/types'

export const cx = (...names: (string | false | null | undefined)[]): string => names.filter(Boolean).join(' ')

type Tone = 'plain' | 'main' | 'amber' | 'bad' | 'ghost'
const TONES: Record<Tone, string> = {
  plain: 'border-line-strong bg-raised text-ink hover:border-faint',
  main: 'border-transparent bg-accent text-void hover:bg-accent-bright',
  amber: 'border-transparent bg-amber text-void hover:bg-amber-bright',
  bad: 'border-red/40 bg-red/10 text-red hover:bg-red/20',
  ghost: 'border-transparent text-soft hover:bg-raised hover:text-ink',
}

export function Button({ tone = 'plain', small, icon: Icon, className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & {
  tone?: Tone
  small?: boolean
  icon?: LucideIcon
}) {
  return (
    <button
      type="button"
      {...rest}
      className={cx(
        'press inline-flex items-center justify-center gap-2 rounded-control border font-medium whitespace-nowrap',
        'disabled:pointer-events-none disabled:opacity-45',
        small ? 'h-8 px-3 text-note' : 'h-10 px-4 text-body',
        TONES[tone],
        className,
      )}
    >
      {Icon && <Icon size={small ? 15 : 17} strokeWidth={1.9} aria-hidden />}
      {children}
    </button>
  )
}

export function IconButton({ icon: Icon, label, className, size = 17, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & {
  icon: LucideIcon
  label: string
  size?: number
}) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      {...rest}
      className={cx(
        'press grid size-8 shrink-0 place-items-center rounded-control text-soft hover:bg-raised hover:text-ink disabled:pointer-events-none disabled:opacity-45',
        className,
      )}
    >
      <Icon size={size} strokeWidth={1.8} aria-hidden />
    </button>
  )
}

/**
 * A screen opens the way the command center does: its name where the eye already is, one line about what is
 * in it right now, and its actions on the same line. The content scrolls on its own.
 */
export function Screen({ title, lead, actions, children }: { title: string; lead?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex h-full min-w-0 flex-1 flex-col bg-void" aria-labelledby="screen-title">
      <header className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4 px-edge pt-edge pb-7 max-md:px-4 max-md:pt-4">
        <div className="min-w-0">
          <h1 id="screen-title" className="wide text-display font-medium max-md:text-title">{title}</h1>
          {lead && <p className="mt-2 max-w-read text-body text-soft">{lead}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2 pt-1">{actions}</div>}
      </header>
      <div className="quiet-scroll min-h-0 flex-1 px-edge pb-12 max-md:px-4">{children}</div>
    </section>
  )
}

/** The name of a group of things on a screen, with what can be done to the whole group. */
export function Heading({ children, aside, className }: { children: ReactNode; aside?: ReactNode; className?: string }) {
  return (
    <div className={cx('flex min-h-8 items-center justify-between gap-4', className)}>
      <h2 className="wide text-heading font-semibold">{children}</h2>
      {aside}
    </div>
  )
}

/** A frame around things that belong together and are changed or read together. */
export function Card({ title, aside, children, className }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx('rounded-card border border-line bg-graphite', className)}>
      {title !== undefined && <Heading aside={aside} className="px-5 pt-4">{title}</Heading>}
      <div className={cx('px-5 pb-5', title === undefined ? 'pt-5' : 'pt-2')}>{children}</div>
    </section>
  )
}

export function Loading({ what }: { what: string }) {
  return (
    <div role="status" className="grid min-h-40 place-items-center text-note text-soft">
      <div className="w-48">
        <p className="mb-2.5 text-center">{what}</p>
        <div className="h-px overflow-hidden bg-line"><div className="h-full w-1/3 -translate-x-full animate-sweep bg-cyan [--tw-translate-x:-100%]" /></div>
      </div>
    </div>
  )
}

/** Nothing here yet: said where the content would begin, with the one thing to do about it. */
export function Empty({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="max-w-read pt-2">
      <p className="wide text-title font-medium text-balance">{title}</p>
      <p className="mt-2 text-body text-pretty text-soft">{children}</p>
      {action && <div className="mt-6 flex flex-wrap gap-2">{action}</div>}
    </div>
  )
}

/** Something did not load: what happened, in the words of the service, and the way to try again. */
export function Failure({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div role="alert" className="max-w-read pt-2">
      <p className="wide flex items-center gap-2.5 text-title font-medium"><TriangleAlert className="shrink-0 text-red" size={22} aria-hidden />This did not load</p>
      <p className="selectable mt-2 text-body text-soft">{message}</p>
      <Button className="mt-6" icon={RotateCw} onClick={retry}>Try again</Button>
    </div>
  )
}

export const RISKS: Record<Risk, { label: string; text: string; dot: string }> = {
  read_only: { label: 'Reads', text: 'text-soft', dot: 'bg-faint' },
  low: { label: 'Easy to undo', text: 'text-cyan', dot: 'bg-cyan' },
  sensitive: { label: 'Changes something', text: 'text-amber', dot: 'bg-amber' },
  destructive: { label: 'Cannot be undone', text: 'text-red', dot: 'bg-red' },
  prohibited: { label: 'Never allowed', text: 'text-red', dot: 'bg-red' },
}

export function RiskTag({ risk }: { risk: Risk }) {
  const { label, text, dot } = RISKS[risk]
  return (
    <span className={cx('inline-flex items-center gap-1.5 text-note whitespace-nowrap', text)}>
      <span className={cx('size-1.5 rounded-full', dot)} aria-hidden />
      {label}
    </span>
  )
}

export function Switch({ on, label, detail, onChange, disabled }: {
  on: boolean
  label: string
  detail?: ReactNode
  onChange: (on: boolean) => void
  disabled?: boolean
}) {
  const id = useId()
  return (
    <div className="flex items-start justify-between gap-8 py-3.5">
      <div className="min-w-0">
        <p id={id} className="text-body font-medium">{label}</p>
        {detail && <p id={`${id}-d`} className="mt-1 max-w-read text-note text-pretty text-soft">{detail}</p>}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-labelledby={id}
        aria-describedby={detail ? `${id}-d` : undefined}
        disabled={disabled}
        onClick={() => onChange(!on)}
        className={cx(
          'relative mt-0.5 h-6 w-10 shrink-0 rounded-full border transition-colors disabled:opacity-45',
          on ? 'border-transparent bg-accent hover:bg-accent-bright' : 'border-line-strong bg-raised hover:border-faint',
        )}
      >
        <span className={cx('absolute top-1/2 left-1 size-4 -translate-y-1/2 rounded-full transition-transform', on ? 'translate-x-3.5 bg-void' : 'bg-soft')} />
      </button>
    </div>
  )
}

export function Choices<T extends string>({ label, value, options, onChange }: {
  label: string
  value: T
  options: readonly { value: T; label: string }[]
  onChange: (value: T) => void
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap gap-0.5 rounded-row border border-line bg-graphite p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          onClick={() => onChange(option.value)}
          className={cx(
            'press h-8 rounded-inset px-3.5 text-note font-medium',
            option.value === value ? 'bg-raised text-ink shadow-edge' : 'text-soft hover:bg-raised/50 hover:text-ink',
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

/** One thing that can be set: what it is, what it means, and what sets it. */
export function Row({ label, detail, children }: { label: string; detail?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-2.5 py-3.5">
      <div className="min-w-0 max-w-brief flex-1 basis-64"><p className="text-body font-medium">{label}</p>{detail && <p className="mt-1 text-note text-pretty text-soft">{detail}</p>}</div>
      {children}
    </div>
  )
}

/** A field to write in, without a width. Its place under the keyboard is shown by the same ring as a button's. */
export const FIELD =
  'h-10 min-w-0 rounded-control border border-line-strong bg-graphite px-3 text-body text-ink placeholder:text-faint transition-colors hover:border-faint select-text disabled:opacity-45'
/** The same field, as wide as the place it stands in. */
export const INPUT = `${FIELD} w-full`

export function TextField({ label, hint, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  const id = useId()
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block text-note font-medium text-soft">{label}</label>
      <input id={id} spellCheck={false} autoComplete="off" aria-describedby={hint ? `${id}-h` : undefined} {...rest} className={INPUT} />
      {hint && <p id={`${id}-h`} className="mt-1.5 text-note text-pretty text-faint">{hint}</p>}
    </div>
  )
}

/** A line of real readings. The scale is fixed, so two pictures can be compared. */
export function Trace({ values, top = 100, tone = 'var(--color-cyan)', label, height = 40 }: {
  values: number[]
  top?: number
  tone?: string
  label: string
  height?: number
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const board = canvas.current
    const pen = board?.getContext('2d')
    if (!board || !pen) return
    const paint = (): void => {
      const density = devicePixelRatio
      const width = board.clientWidth
      const tall = board.clientHeight
      board.width = width * density
      board.height = tall * density
      pen.scale(density, density)
      const colour = tone.startsWith('var(') ? getComputedStyle(board).getPropertyValue(tone.slice(4, -1)) : tone
      // The ground it stands on, so that the minutes nothing was measured in yet do not look like a hole.
      pen.globalAlpha = 0.22
      pen.fillStyle = colour
      pen.fillRect(0, tall - 1, width, 1)
      pen.globalAlpha = 1
      if (values.length < 2) return
      const step = width / 119
      const start = width - (values.length - 1) * step
      const y = (value: number): number => tall - 1.5 - (Math.min(value, top) / top) * (tall - 3)
      pen.beginPath()
      values.forEach((value, index) => (index ? pen.lineTo(start + index * step, y(value)) : pen.moveTo(start, y(value))))
      pen.strokeStyle = colour
      pen.lineWidth = 1.5
      pen.lineJoin = 'round'
      pen.stroke()
      pen.lineTo(width, tall)
      pen.lineTo(start, tall)
      pen.globalAlpha = 0.1
      pen.fillStyle = colour
      pen.fill()
    }
    paint()
    const resize = new ResizeObserver(paint)
    resize.observe(board)
    return () => resize.disconnect()
  }, [values, top, tone])
  return <canvas ref={canvas} role="img" aria-label={label} className="block w-full" style={{ height }} />
}

export function Meter({ value, warn = 90, label }: { value: number; warn?: number; label: string }) {
  return (
    <div role="meter" aria-label={label} aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100} className="h-1 overflow-hidden rounded-full bg-line">
      <div className={cx('h-full origin-left rounded-full transition-transform duration-(--move)', value >= warn ? 'bg-amber' : 'bg-cyan')} style={{ transform: `scaleX(${Math.min(1, value / 100)})` }} />
    </div>
  )
}
