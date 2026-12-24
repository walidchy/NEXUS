import { type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, useEffect, useId, useRef } from 'react'
import { type LucideIcon, RotateCw, TriangleAlert } from 'lucide-react'
import type { Risk } from '@/lib/types'

export const cx = (...names: (string | false | null | undefined)[]): string => names.filter(Boolean).join(' ')

type Tone = 'plain' | 'main' | 'amber' | 'bad' | 'ghost'
const TONES: Record<Tone, string> = {
  plain: 'border-line bg-raised text-ink hover:border-line-strong',
  main: 'border-transparent bg-cyan text-void hover:bg-[#7cf0fb]',
  amber: 'border-transparent bg-amber text-void hover:bg-[#ffcb7d]',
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
        'inline-flex items-center justify-center gap-2 rounded-lg border font-medium whitespace-nowrap transition-colors duration-150',
        'disabled:pointer-events-none disabled:opacity-45',
        small ? 'h-7 px-2.5 text-[13px]' : 'h-9 px-3.5 text-sm',
        TONES[tone],
        className,
      )}
    >
      {Icon && <Icon size={small ? 14 : 16} strokeWidth={1.9} aria-hidden />}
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
        'grid size-8 shrink-0 place-items-center rounded-lg text-soft transition-colors hover:bg-raised hover:text-ink disabled:pointer-events-none disabled:opacity-40',
        className,
      )}
    >
      <Icon size={size} strokeWidth={1.8} aria-hidden />
    </button>
  )
}

/** A screen: its name, what it is for, its actions and its content, which scrolls on its own. */
export function Screen({ title, lead, actions, children }: { title: string; lead?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex h-full min-w-0 flex-1 flex-col bg-void" aria-labelledby="screen-title">
      <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 px-8 pt-7 pb-5 max-md:px-5">
        <div className="min-w-0">
          <h1 id="screen-title" className="wide text-[26px] leading-tight font-medium tracking-[-0.01em]">{title}</h1>
          {lead && <p className="mt-1 max-w-[68ch] text-sm text-soft">{lead}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </header>
      <div className="quiet-scroll min-h-0 flex-1 px-8 pb-10 max-md:px-5">{children}</div>
    </section>
  )
}

export function Card({ title, aside, children, className }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx('rounded-2xl border border-line bg-graphite', className)}>
      {title !== undefined && (
        <header className="flex items-center justify-between gap-3 px-4 pt-3.5 pb-1">
          <h2 className="text-sm font-semibold">{title}</h2>
          {aside}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function Loading({ what }: { what: string }) {
  return (
    <div role="status" className="grid min-h-40 place-items-center text-sm text-soft">
      <div className="w-44">
        <p className="mb-2 text-center">{what}</p>
        <div className="h-px overflow-hidden bg-line"><div className="h-full w-1/3 -translate-x-full animate-sweep bg-cyan [--tw-translate-x:-100%]" /></div>
      </div>
    </div>
  )
}

export function Empty({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="grid min-h-56 place-items-center rounded-2xl border border-dashed border-line px-6 py-10 text-center">
      <div className="max-w-md">
        <p className="wide text-lg font-medium">{title}</p>
        <p className="mt-1.5 text-sm text-soft">{children}</p>
        {action && <div className="mt-5 flex flex-wrap justify-center gap-2">{action}</div>}
      </div>
    </div>
  )
}

export function Failure({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div role="alert" className="grid min-h-56 place-items-center text-center">
      <div>
        <TriangleAlert className="mx-auto text-red" size={22} aria-hidden />
        <p className="mt-3 text-sm">{message}</p>
        <Button className="mt-4" icon={RotateCw} onClick={retry}>Try again</Button>
      </div>
    </div>
  )
}

export const RISKS: Record<Risk, { label: string; text: string; dot: string }> = {
  read_only: { label: 'Reads', text: 'text-soft', dot: 'bg-faint' },
  low: { label: 'Opens or starts', text: 'text-cyan', dot: 'bg-cyan' },
  sensitive: { label: 'Changes something', text: 'text-amber', dot: 'bg-amber' },
  destructive: { label: 'Cannot be undone', text: 'text-red', dot: 'bg-red' },
  prohibited: { label: 'Never allowed', text: 'text-red', dot: 'bg-red' },
}

export function RiskTag({ risk }: { risk: Risk }) {
  const { label, text, dot } = RISKS[risk]
  return (
    <span className={cx('inline-flex items-center gap-1.5 text-[13px] whitespace-nowrap', text)}>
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
    <div className={cx('flex items-start justify-between gap-6 py-3', disabled && 'opacity-50')}>
      <div className="min-w-0">
        <p id={id} className="text-sm font-medium">{label}</p>
        {detail && <p id={`${id}-d`} className="mt-0.5 max-w-[60ch] text-[13px] text-soft">{detail}</p>}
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
          'relative mt-0.5 h-6 w-10 shrink-0 rounded-full border transition-colors duration-200',
          on ? 'border-transparent bg-cyan' : 'border-line-strong bg-raised',
        )}
      >
        <span className={cx('absolute top-1/2 left-1 size-4 -translate-y-1/2 rounded-full transition-transform duration-200 ease-settle', on ? 'translate-x-3.5 bg-void' : 'bg-soft')} />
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
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap gap-0.5 rounded-xl border border-line bg-graphite p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          onClick={() => onChange(option.value)}
          className={cx(
            'h-8 rounded-[9px] px-3 text-[13px] font-medium transition-colors',
            option.value === value ? 'bg-raised text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)]' : 'text-soft hover:text-ink',
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

export const INPUT =
  'h-9 w-full min-w-0 rounded-lg border border-line bg-graphite px-3 text-sm text-ink placeholder:text-faint transition-colors hover:border-line-strong focus:border-cyan focus:outline-none select-text'

export function TextField({ label, hint, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  const id = useId()
  return (
    <label htmlFor={id} className={cx('block', className)}>
      <span className="mb-1.5 block text-[13px] font-medium text-soft">{label}</span>
      <input id={id} spellCheck={false} autoComplete="off" {...rest} className={INPUT} />
      {hint && <span className="mt-1 block text-[13px] text-faint">{hint}</span>}
    </label>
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
      if (values.length < 2) return
      const colour = tone.startsWith('var(') ? getComputedStyle(board).getPropertyValue(tone.slice(4, -1)) : tone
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
      <div className={cx('h-full origin-left rounded-full transition-transform duration-500 ease-settle', value >= warn ? 'bg-amber' : 'bg-cyan')} style={{ transform: `scaleX(${Math.min(1, value / 100)})` }} />
    </div>
  )
}
