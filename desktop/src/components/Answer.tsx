import { Fragment, type ReactNode } from 'react'
import { cx } from '@/components/ui'

/** One part of an answer: a paragraph, a heading, a list, or lines of code kept as they are. */
type Part =
  | { kind: 'text'; text: string }
  | { kind: 'heading'; text: string }
  | { kind: 'code'; text: string }
  | { kind: 'list'; ordered: boolean; from: number; items: string[] }

const FENCE = /^\s*(```|~~~)/
const HEADING = /^#{1,6}\s+(.+?)\s*#*$/
const BULLET = /^\s*[-*•]\s+(.+)$/
const NUMBER = /^\s*(\d{1,3})[.)]\s+(.+)$/

/** What a language model writes, cut into parts. Only what people see in a chat every day is read as a sign. */
export function parts(text: string): Part[] {
  const found: Part[] = []
  const lines = text.split('\n')
  for (let at = 0; at < lines.length; at++) {
    const line = lines[at] ?? ''
    if (FENCE.test(line)) {
      const code: string[] = []
      // The end of the code may still be on its way while the model writes.
      while (++at < lines.length && !FENCE.test(lines[at] ?? '')) code.push(lines[at] ?? '')
      found.push({ kind: 'code', text: code.join('\n') })
      continue
    }
    const heading = HEADING.exec(line)
    if (heading) {
      found.push({ kind: 'heading', text: heading[1] ?? '' })
      continue
    }
    const bullet = BULLET.exec(line)
    const number = NUMBER.exec(line)
    const last = found.at(-1)
    if (bullet || number) {
      const item = (bullet ? bullet[1] : number?.[2]) ?? ''
      if (last?.kind === 'list' && last.ordered === Boolean(number)) last.items.push(item)
      else found.push({ kind: 'list', ordered: Boolean(number), from: Number(number?.[1] ?? 1), items: [item] })
    } else if (!line.trim()) {
      found.push({ kind: 'text', text: '' })
    } else if (last?.kind === 'text' && last.text) {
      last.text += `\n${line}`
    } else {
      found.push({ kind: 'text', text: line })
    }
  }
  return found.filter((part) => part.kind !== 'text' || part.text)
}

/** Bold words and code inside a line. Everything else, a lone star or a name_with_lines too, stays as it was written. */
function inline(text: string): ReactNode {
  return text.split(/(`[^`\n]+`|\*\*(?=\S)[^\n]+?(?<=\S)\*\*)/).map((piece, index) => {
    if (index % 2 === 0) return <Fragment key={index}>{piece}</Fragment>
    return piece.startsWith('`')
      ? <code key={index} className="num rounded-tag bg-raised px-1 py-0.5">{piece.slice(1, -1)}</code>
      : <strong key={index} className="font-semibold">{piece.slice(2, -2)}</strong>
  })
}

/** The same answer in the few lines of a caption: a list keeps its dots, and nothing else is set apart. */
export function Lines({ text }: { text: string }) {
  return <>{inline(text.replace(/^\s*(?:```|~~~).*\n?/gm, '').replace(/^\s*[-*]\s+/gm, '• ').replace(/^#{1,6}\s+/gm, ''))}</>
}

export function Answer({ text, children }: { text: string; children?: ReactNode }) {
  const cut = parts(text)
  return (
    <div dir="auto" className="selectable grid max-w-read gap-2.5 text-body break-words">
      {cut.map((part, index) => {
        const end = index === cut.length - 1 ? children : null
        if (part.kind === 'code') return <pre key={index} className="num quiet-scroll overflow-x-auto rounded-row border border-line bg-graphite px-3.5 py-3">{part.text}{end}</pre>
        if (part.kind === 'heading') return <p key={index} className="font-semibold">{inline(part.text)}{end}</p>
        if (part.kind === 'text') return <p key={index} className="whitespace-pre-line">{inline(part.text)}{end}</p>
        const items = part.items.map((item, place) => <li key={place}>{inline(item)}{place === part.items.length - 1 && end}</li>)
        const look = cx('grid gap-1 pl-5 marker:text-faint', part.ordered ? 'list-decimal' : 'list-disc')
        return part.ordered ? <ol key={index} start={part.from} className={look}>{items}</ol> : <ul key={index} className={look}>{items}</ul>
      })}
      {cut.length === 0 && children}
    </div>
  )
}
