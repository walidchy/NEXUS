/** Numbers, times and states, written the way people read them. */

import type { PlanState } from './types'

/** How a plan stands, in a word. */
export const PLAN_STATE: Record<PlanState, string> = {
  planned: 'Planned', waiting: 'Needs you', running: 'Working', completed: 'Done', failed: 'Not finished', cancelled: 'Cancelled', interrupted: 'Interrupted',
}

export const percent = (value: number): string => `${Math.round(value)}%`

export function bytes(value: number): string {
  if (value < 1e3) return `${Math.round(value)} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let size = value
  let unit = -1
  while (size >= 1000 && unit < units.length - 1) {
    size /= 1000
    unit += 1
  }
  return `${size >= 100 ? Math.round(size) : size.toFixed(1)} ${units[unit] ?? 'B'}`
}

export const rate = (value: number): string => `${bytes(value)}/s`

export function span(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))} s`
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  return hours < 24 ? `${hours} h ${minutes % 60} min` : `${Math.floor(hours / 24)} d ${hours % 24} h`
}

export const took = (from: string | null, to: string | null): string => {
  if (!from) return ''
  const milliseconds = (to ? Date.parse(to) : Date.now()) - Date.parse(from)
  if (milliseconds < 1000) return `${Math.max(1, Math.round(milliseconds))} ms`
  return milliseconds < 60_000 ? `${(milliseconds / 1000).toFixed(1)} s` : span(milliseconds / 1000)
}

const clock = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const day = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short' })

export function time(value: string | number): string {
  const moment = new Date(value)
  return Number.isNaN(moment.getTime()) ? '' : clock.format(moment)
}

/** A moment that is none leaves an empty place. It is no reason to take the whole screen down. */
export function when(value: string | number, now = Date.now()): string {
  const moment = new Date(value)
  if (Number.isNaN(moment.getTime())) return ''
  const apart = now - moment.getTime()
  if (apart >= 0 && apart < 45_000) return 'now'
  if (apart >= 0 && apart < 3_600_000) return `${Math.max(1, Math.round(apart / 60_000))} min ago`
  const today = new Date(now)
  if (moment.toDateString() === today.toDateString()) return clock.format(moment)
  return `${day.format(moment)}, ${clock.format(moment)}`
}

/** `/home/walid/code/nexus` → `~/code/nexus`, and only the end of a long path. */
export function place(path: string): string {
  const short = path.replace(/^(?:\/home\/[^/]+|\/Users\/[^/]+|[A-Za-z]:\\Users\\[^\\]+)(?=[\\/]|$)/, '~')
  return short.length > 56 ? `…${short.slice(-54)}` : short
}

export const plural = (count: number, one: string, many = `${one}s`): string => `${count} ${count === 1 ? one : many}`

const SERVICES: Record<string, string> = { postgresql: 'PostgreSQL', mysql: 'MySQL', mongodb: 'MongoDB', redis: 'Redis', docker: 'Docker', ollama: 'Ollama', rabbitmq: 'RabbitMQ' }
export const service = (id: string): string => SERVICES[id] ?? id

/** “call Sara”, as somebody said it, at the beginning of a line. */
export const sentence = (text: string): string => text.charAt(0).toLocaleUpperCase() + text.slice(1)
