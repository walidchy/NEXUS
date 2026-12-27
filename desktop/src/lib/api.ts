import type { Language } from './types'

/** Where the service listens and the key it accepts. Both change every time NEXUS starts. */
export interface Connection { base: string; token: string }

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

export const inTauri = '__TAURI_INTERNALS__' in window

let connection: Connection | null = null

/** The window asks its own shell. A browser tab reads the address NEXUS printed, once. */
export async function connect(): Promise<Connection> {
  if (connection) return connection
  if (inTauri) {
    const { invoke } = await import('@tauri-apps/api/core')
    const { port, token } = await invoke<{ port: number; token: string }>('connection')
    connection = { base: `http://127.0.0.1:${port}`, token }
    return connection
  }
  const given = new URLSearchParams(location.hash.slice(1))
  const token = given.get('token')
  if (token) {
    const port = given.get('port')
    const base = port ? `http://127.0.0.1:${port}` : location.origin
    sessionStorage.setItem('nexus', JSON.stringify({ base, token }))
    // The key does not stay in the address bar or the history.
    history.replaceState(null, '', `${location.pathname}${location.search}#/${given.get('screen') ?? ''}`)
    dispatchEvent(new HashChangeEvent('hashchange'))
  }
  const saved = sessionStorage.getItem('nexus')
  if (!saved) throw new ApiError(401, 'Open NEXUS from its icon, or with the address that `nexus serve` prints.')
  connection = JSON.parse(saved) as Connection
  return connection
}

/** After a restart of the service the old address is worth nothing. */
export function forgetConnection(): void {
  connection = null
}

export async function call<T>(method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE', path: string, body?: unknown): Promise<T> {
  const { base, token } = await connect()
  let answer: Response
  try {
    answer = await fetch(`${base}/api${path}`, {
      method,
      headers: { authorization: `Bearer ${token}`, ...(body === undefined ? {} : { 'content-type': 'application/json' }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })
  } catch {
    throw new ApiError(0, 'The service does not answer.')
  }
  if (!answer.ok) throw new ApiError(answer.status, await reason(answer))
  if (answer.status === 204) return undefined as T
  return (await answer.json()) as T
}

async function reason(answer: Response): Promise<string> {
  try {
    const { detail } = (await answer.json()) as { detail?: string | { msg: string }[] }
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail) && detail[0]) return detail[0].msg.replace(/^Value error, /, '')
  } catch {
    // The answer was not JSON.
  }
  return `The service answered ${answer.status}.`
}

export const api = {
  get: <T>(path: string) => call<T>('GET', path),
  post: <T>(path: string, body?: unknown) => call<T>('POST', path, body ?? {}),
  put: <T>(path: string, body: unknown) => call<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => call<T>('PATCH', path, body),
  remove: <T = undefined>(path: string) => call<T>('DELETE', path),
}

export async function speech(text: string, language: Language): Promise<ArrayBuffer> {
  const { base, token } = await connect()
  const answer = await fetch(`${base}/api/voice/speak`, {
    method: 'POST',
    headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
    body: JSON.stringify({ text, language }),
  })
  if (!answer.ok) throw new ApiError(answer.status, await reason(answer))
  return answer.arrayBuffer()
}

/** Saves an export. The key travels in a header, so a plain link would not work. */
export async function save(path: string, name: string): Promise<void> {
  const { base, token } = await connect()
  const answer = await fetch(`${base}/api${path}`, { headers: { authorization: `Bearer ${token}` } })
  if (!answer.ok) throw new ApiError(answer.status, await reason(answer))
  const link = document.createElement('a')
  link.href = URL.createObjectURL(await answer.blob())
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
}

export async function socket(path: '/events' | '/voice'): Promise<WebSocket> {
  const { base, token } = await connect()
  return new WebSocket(`${base.replace(/^http/, 'ws')}/api${path}`, ['nexus', token])
}
