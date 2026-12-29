import type { Step } from '@/lib/types'
import { cx } from './ui'

/** Whether a step sends an e-mail. What is asked about it is whether to send it, and not whether to allow something. */
export const sends = (step: Step): boolean => step.tool === 'mail.send'

/** The e-mail that waits for a yes, all of it: what leaves is what was read here. */
export function Letter({ step, className }: { step: Step; className?: string }) {
  const { to, subject, text } = step.params
  return (
    <div className={cx('selectable rounded-row border border-line bg-void/50 px-3.5 py-3 text-body', className)}>
      <p className="text-note break-all text-soft">To <span className="text-ink">{String(to)}</span></p>
      <p className="mt-1 font-medium break-words">{String(subject)}</p>
      <p className="quiet-scroll mt-2 max-h-56 overflow-y-auto break-words whitespace-pre-wrap text-soft">{String(text)}</p>
    </div>
  )
}
