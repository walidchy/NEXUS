/** Whether what the service answers is what the window reads.
 *
 * The answers are JSON, so nothing else compares the two: a name that differs is found when a screen stops. Here every
 * answer of the real service is written into a file as it came, next to the type the window reads it with, and the
 * compiler says what does not fit. */
import type { APIRequestContext } from '@playwright/test'
import { spawnSync } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

/** What the window asks for, and the type it gives the answer. */
const ANSWERS: Record<string, string> = {
  '/state': 'State',
  '/conversations': 'Chat[]',
  '/plans?limit=20': 'Plan[]',
  '/notifications': '{ upcoming: Notice[] }',
  '/memories': 'Memory[]',
  '/audit?limit=20': 'AuditEntry[]',
  '/audit/verify': 'AuditCheck',
  '/guardian': 'Guardian',
  '/updates': 'Update',
  '/machine/processes': 'Process[]',
  '/machine/ports': 'Port[]',
  '/projects': 'Project[]',
  '/automations': 'Automation[]',
  '/downloads': 'Download[]',
  '/diagnostics': 'Diagnosis',
  '/backups': 'Backup[]',
  '/phone': 'PhoneLink',
  '/day': 'Day',
  '/day/ahead': 'Mark[]',
}

export async function mismatches(request: APIRequestContext, token: string): Promise<{ said: string; empty: string[] }> {
  const headers = { authorization: `Bearer ${token}` }
  const read = async (path: string): Promise<unknown> => (await request.get(`/api${path}`, { headers })).json()
  const chats = (await read('/conversations')) as { id: string }[]
  const found: [string, string, unknown][] = await Promise.all(Object.entries(ANSWERS).map(async ([path, type]): Promise<[string, string, unknown]> => [path, type, await read(path)]))
  for (const { id } of chats.slice(0, 5)) found.push([`/conversations/${id}`, 'Message[]', await read(`/conversations/${id}`)])
  const automations = found.find(([path]) => path === '/automations')?.[2] as { id: string }[]
  for (const { id } of automations.slice(0, 2)) found.push([`/automations/${id}/review`, 'Review', await read(`/automations/${id}/review`)])
  const names = [...new Set(found.map(([, type]) => /\w+(?=(?:\[\])?(?: }|$))/.exec(type)?.[0] ?? type))].sort()
  const file = resolve('test-results/contract.ts')
  mkdirSync(resolve('test-results'), { recursive: true })
  writeFileSync(file, [
    `import type { ${names.join(', ')} } from '../src/lib/types'`,
    // What came is read only, and may hold more than the window reads.
    'type Read<T> = unknown extends T ? unknown : T extends string | number | boolean | null | undefined ? T : T extends readonly (infer Item)[] ? readonly Read<Item>[] : { readonly [Name in keyof T]: Read<T[Name]> }',
    ...found.flatMap(([path, type, answer], index) => [`// ${path}`, `const came${index} = ${JSON.stringify(answer)} as const`, `export const answer${index}: Read<${type}> = came${index}`]),
    '',
  ].join('\n'))
  const { stdout, stderr } = spawnSync(process.execPath, ['node_modules/typescript/bin/tsc', '--noEmit', '--strict', '--skipLibCheck', '--ignoreConfig', '--target', 'es2023', '--module', 'esnext', '--moduleResolution', 'bundler', file], { encoding: 'utf8' })
  // A list with nothing in it says nothing about what would be in it.
  const empty = found.filter(([path, type, answer]) => type.endsWith('[]') && ANSWERS[path] && (answer as unknown[]).length === 0).map(([path]) => path)
  return { said: `${stdout}${stderr}`.trim(), empty }
}
