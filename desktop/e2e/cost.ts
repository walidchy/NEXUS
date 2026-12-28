// What the installed NEXUS costs the processor in each of the states a day is made of.
//
// It plays nobody and changes nothing: it starts the program, looks at its own page through the port that WebView2
// opens for tools, and counts the processor time of every process that belongs to it. The numbers are for the machine
// it runs on. One without a graphics card shows the worst that the picture of the core can cost.
//
//   node e2e/cost.ts <path of NEXUS.exe> [<seconds for each state>] [--think]
import { execFileSync, spawn } from 'node:child_process'
import { writeFileSync } from 'node:fs'
import { cpus } from 'node:os'
import { chromium, type Browser, type Page } from '@playwright/test'

interface Process { ProcessId: number; ParentProcessId: number; Name: string; CommandLine: string | null; KernelModeTime: number; UserModeTime: number }
interface Tauri { __TAURI_INTERNALS__: { invoke: (command: string) => Promise<{ port: number; token: string }> } }

const [program = '', wanted = '20', ...rest] = process.argv.slice(2)
const seconds = Number(wanted)
const cores = cpus().length
const port = 9333
const pause = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms))
const shell = (script: string): string => execFileSync('pwsh', ['-NoProfile', '-NonInteractive', '-Command', script], { encoding: 'utf8', maxBuffer: 32 << 20 })

// Asked for in the registry: a program that runs with the rights of an administrator, as on GitHub, does not listen to
// the environment. It is taken back at the end.
const KEY = 'HKLM:\\Software\\Policies\\Microsoft\\Edge\\WebView2\\AdditionalBrowserArguments'
shell(`New-Item '${KEY}' -Force | Out-Null; Set-ItemProperty '${KEY}' -Name 'NEXUS.exe' -Value '--remote-debugging-port=${port}'`)
const child = spawn(program, [], { stdio: 'ignore' })

/** The processor time so far, in seconds, of the program and of everything it started, by what each one is for. */
function used(): Record<string, number> {
  const all = JSON.parse(shell('Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId, Name, CommandLine, KernelModeTime, UserModeTime | ConvertTo-Json -Depth 2 -Compress')) as Process[]
  const mine = new Set([child.pid])
  for (let before = 0; before !== mine.size;) {
    before = mine.size
    for (const one of all) if (mine.has(one.ParentProcessId)) mine.add(one.ProcessId)
  }
  const sums: Record<string, number> = {}
  for (const one of all) {
    if (!mine.has(one.ProcessId)) continue
    const type = /--type=([\w-]+)/.exec(one.CommandLine ?? '')?.[1]
    const name = one.Name === 'msedgewebview2.exe' ? `webview ${type ?? 'browser'}` : one.Name
    sums[name] = (sums[name] ?? 0) + (one.KernelModeTime + one.UserModeTime) / 1e7
  }
  return sums
}

/** What the page itself knows: whether it thinks it is seen, and how many turns it gets to draw in a second. */
const look = (page: Page): Promise<unknown> =>
  page
    .evaluate(async () => {
      let turns = 0
      const count = (): void => {
        turns += 1
        running = requestAnimationFrame(count)
      }
      let running = requestAnimationFrame(count)
      await new Promise((done) => setTimeout(done, 4000))
      cancelAnimationFrame(running)
      const core = document.querySelector<HTMLElement>('[data-renderer]')?.dataset['renderer'] ?? 'none'
      return { seen: document.visibilityState, focus: document.hasFocus(), turns: Math.round(turns / 4), core }
    })
    .catch((error: unknown) => String(error).split('\n')[0])

const results: unknown[] = []
/** Leave it alone for a while in the state it is in, and write down what that cost. */
async function measure(state: string, pages: Record<string, Page> = {}): Promise<void> {
  await pause(3000)
  const seen: Record<string, unknown> = {}
  for (const [name, page] of Object.entries(pages)) seen[name] = await look(page)
  const [before, began] = [used(), performance.now()]
  await pause(seconds * 1000)
  const [after, time] = [used(), (performance.now() - began) / 1000]
  const share: Record<string, number> = {}
  let sum = 0
  for (const [name, total] of Object.entries(after)) {
    // Of one core, in percent.
    const part = (100 * (total - (before[name] ?? 0))) / time
    sum += part
    if (part >= 0.1) share[name] = Number(part.toFixed(1))
  }
  const row = { state, of_the_whole_processor: Number((sum / cores).toFixed(2)), of_one_core: Number(sum.toFixed(1)), share, pages: seen }
  results.push(row)
  console.log(JSON.stringify(row))
}

async function connect(): Promise<Browser> {
  for (let turn = 0; ; turn += 1) {
    await pause(1000)
    try {
      return await chromium.connectOverCDP(`http://127.0.0.1:${port}`)
    } catch (error) {
      if (turn < 60) continue
      console.log(shell("Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe'\" | Select-Object -First 2 -ExpandProperty CommandLine"))
      throw error
    }
  }
}

try {
  const browser = await connect()
  const find = async (is: (url: string) => boolean): Promise<Page> => {
    for (let turn = 0; ; turn += 1) {
      const pages = browser.contexts().flatMap((context) => context.pages())
      const found = pages.find((page) => is(page.url()))
      if (found) return found
      if (turn > 60) throw new Error(`No such page: ${pages.map((page) => page.url()).join(', ')}`)
      await pause(1000)
    }
  }
  const main = await find((url) => url.startsWith('http') && !/overlay|ring/.test(url))
  const small = await find((url) => url.includes('overlay'))
  await main.waitForSelector('[data-core], h1', { timeout: 60_000 })
  const graphics = await main.evaluate(() => {
    const gl = document.createElement('canvas').getContext('webgl2')
    const info = gl?.getExtension('WEBGL_debug_renderer_info')
    return { name: info ? String(gl?.getParameter(info.UNMASKED_RENDERER_WEBGL)) : 'none', size: [innerWidth, innerHeight, devicePixelRatio] }
  })
  console.log(JSON.stringify({ processors: cores, model: cpus()[0]?.model, graphics }))

  const api = (method: string, path: string, body?: object): Promise<unknown> =>
    main.evaluate(
      async ({ method, path, body }) => {
        const { port, token } = await (window as unknown as Tauri).__TAURI_INTERNALS__.invoke('connection')
        const answer = await fetch(`http://127.0.0.1:${port}/api${path}`, {
          method,
          headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
          ...(body ? { body: JSON.stringify(body) } : {}),
        })
        return (await answer.json()) as unknown
      },
      { method, path, body },
    )
  await api('PATCH', '/settings', { trust: 'full', trust_chosen: true })
  await main.reload()
  await pause(20_000)

  const both = { main, small }
  await measure('the window is open and in front', both)
  await main.getByRole('button', { name: 'Minimise' }).click()
  await measure('the window is minimised', both)
  shell(`Add-Type -Name W -Namespace N -MemberDefinition '[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);'; [N.W]::ShowWindow((Get-Process -Id ${child.pid}).MainWindowHandle, 9)`)
  await main.getByRole('button', { name: 'Settings' }).click()
  await measure('the settings are open', both)

  // A conversation, and then the window is closed: NEXUS goes on near the clock, with its small window ready.
  await main.getByRole('button', { name: 'Center' }).click()
  await api('POST', '/orders', { text: 'what time is it?' })
  await pause(4000)
  if (rest.includes('--think')) {
    await api('POST', '/downloads/mind-quick')
    for (let state = ''; state !== 'ready'; await pause(5000)) {
      state = ((await api('GET', '/downloads')) as { id: string; state: string }[]).find((pack) => pack.id === 'mind-quick')?.state ?? ''
      if (state === 'failed') throw new Error('The model could not be fetched')
    }
    await pause(90_000)
    await api('POST', '/orders', { text: 'Explain in about two hundred words how a refrigerator keeps food cold.' })
    await measure('the model on this computer writes an answer', both)
  }
  await main.getByRole('button', { name: 'Close to the tray' }).click().catch(() => undefined)
  await measure('only near the clock', { small })
} finally {
  writeFileSync('cost.json', JSON.stringify({ processors: cores, model: cpus()[0]?.model, results }, null, 2))
  child.kill()
  shell(`Remove-ItemProperty '${KEY}' -Name 'NEXUS.exe' -ErrorAction SilentlyContinue`)
}
