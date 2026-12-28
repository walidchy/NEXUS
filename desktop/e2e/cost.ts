// What the installed NEXUS costs the processor in each of the states a day is made of.
//
// It uses the program for some minutes, as a person would: the window in front, behind another program, minimised and
// closed, the small window called and gone again, and with --think the model at work. In each state it counts the
// processor time of every process that belongs to NEXUS. The numbers are for the machine it runs on. One without a
// graphics card shows the worst that the picture of the core can cost.
//
// The pages are asked through the port that WebView2 opens for tools, and not with Playwright. That one tells every
// page that it has the focus and is being filmed, and a page that is filmed goes on drawing when nobody can see it.
//
//   node e2e/cost.ts <path of NEXUS.exe> [<seconds for each state>] [--think]
import { spawn } from 'node:child_process'
import { writeFileSync } from 'node:fs'
import { cpus } from 'node:os'
import { createInterface } from 'node:readline'

const [program = '', wanted = '20', ...rest] = process.argv.slice(2)
const seconds = Number(wanted)
const cores = cpus().length
const port = 9333
const pause = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms))
const say = (what: string): void => console.log(`${(performance.now() / 1000).toFixed(0).padStart(5)} s  ${what}`)
/** What went wrong, and why: a request that failed says only in its cause who refused it. */
const words = (error: unknown): string => (error instanceof Error && error.cause instanceof Error ? `${error} (${error.cause})` : String(error))
/** Asks again every half second until there is an answer. */
async function until<T>(what: string, look: () => Promise<T | undefined | null | false>, patience = 60): Promise<T> {
  say(`waiting for ${what}`)
  let problem = ''
  for (const began = performance.now(); performance.now() - began < patience * 1000; await pause(500)) {
    const found = await look().catch((error: unknown) => void (problem = words(error)))
    if (found) {
      if (problem) say(`${what} came after: ${problem}`)
      return found
    }
  }
  throw new Error(`Waited in vain for ${what}. ${problem}`)
}

// -- Windows ---------------------------------------------------------------------------------

/** One PowerShell for the whole run. A new one for every question would be work of its own for this processor. */
const LOOP = `
Add-Type -Namespace Native -Name Screen -MemberDefinition '
  [DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr window, int how);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr window);
  [DllImport("user32.dll")] public static extern void mouse_event(uint what, int left, int top, uint data, System.UIntPtr extra);
  [DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(System.IntPtr window, out uint process);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int left, int top);
  [DllImport("user32.dll")] public static extern bool IsHungAppWindow(System.IntPtr window);
  [DllImport("user32.dll")] public static extern bool SystemParametersInfoW(uint what, uint size, System.IntPtr value, uint how);
  [DllImport("user32.dll")] public static extern bool IsIconic(System.IntPtr window);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(System.IntPtr window);
  [DllImport("user32.dll")] static extern int GetWindowTextLengthW(System.IntPtr window);
  [DllImport("user32.dll")] static extern int GetWindowLongW(System.IntPtr window, int which);
  delegate bool Each(System.IntPtr window, System.IntPtr extra);
  [DllImport("user32.dll")] static extern bool EnumWindows(Each each, System.IntPtr extra);
  // NEXUS also keeps windows for its keys, its icon and a second start. Nobody sees them, but Windows calls them
  // visible, and one has a title. The one that is meant is in the taskbar, where such tool windows (0x80) never are.
  public static System.IntPtr Of(uint wanted) {
    System.IntPtr found = System.IntPtr.Zero;
    EnumWindows(delegate(System.IntPtr window, System.IntPtr extra) {
      uint process;
      GetWindowThreadProcessId(window, out process);
      if (process != wanted || !IsWindowVisible(window) || GetWindowTextLengthW(window) == 0 || (GetWindowLongW(window, -20) & 0x80) != 0) return true;
      found = window;
      return false;
    }, System.IntPtr.Zero);
    return found;
  }
  [DllImport("user32.dll")] public static extern void keybd_event(byte key, byte scan, uint flags, System.UIntPtr extra);'
$ErrorActionPreference = 'Stop'
while ($null -ne ($line = [Console]::In.ReadLine())) {
  $said = try { @(& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line))))) -join "\`n" } catch { "FAILED $_" }
  [Console]::Out.WriteLine([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($said)))
}`
const encoded = (script: string): string[] => ['-NoProfile', '-NonInteractive', '-EncodedCommand', Buffer.from(script, 'utf16le').toString('base64')]
const windows = spawn('pwsh', encoded(LOOP), { stdio: ['pipe', 'pipe', 'inherit'] })
const answers = createInterface(windows.stdout)[Symbol.asyncIterator]()
async function shell(script: string): Promise<string> {
  windows.stdin.write(`${Buffer.from(script).toString('base64')}\n`)
  const answer = await Promise.race([answers.next(), pause(60_000)])
  const said = !answer ? 'FAILED No answer in a minute' : answer.done ? 'FAILED PowerShell has ended' : Buffer.from(answer.value, 'base64').toString()
  if (said.startsWith('FAILED')) throw new Error(`${said.slice(7)}, in: ${script.slice(0, 200)}`)
  return said
}

/** Another program, with one window that covers the whole screen and does nothing. */
const OTHER = `
Add-Type -AssemblyName System.Windows.Forms
$form = [Windows.Forms.Form]::new()
$form.Text = 'Another program'
$form.WindowState = 'Maximized'
[Windows.Forms.Application]::Run($form)`

// Asked for in the registry: a program that runs with the rights of an administrator, as on GitHub, does not listen to
// the environment. It is taken back at the end.
const KEY = 'HKLM:\\Software\\Policies\\Microsoft\\Edge\\WebView2\\AdditionalBrowserArguments'
await shell(`New-Item '${KEY}' -Force | Out-Null; Set-ItemProperty '${KEY}' -Name 'NEXUS.exe' -Value '--remote-debugging-port=${port}'`)
// A server shows no animations, and NEXUS then holds still. On a computer that somebody uses, it moves.
const animations = (on: number): Promise<string> => shell(`[Native.Screen]::SystemParametersInfoW(0x1043, 0, [IntPtr]${on}, 2) | Out-Null`)
await animations(1)
const child = spawn(program, [], { stdio: 'ignore' })

/** The keys go down in this order and up again in the other. */
const press = (...keys: number[]): Promise<string> =>
  shell(`foreach ($key in ${keys.join(', ')}) { [Native.Screen]::keybd_event($key, 0, 0, [UIntPtr]::Zero) }; Start-Sleep -Milliseconds 120; foreach ($key in ${keys.toReversed().join(', ')}) { [Native.Screen]::keybd_event($key, 0, 2, [UIntPtr]::Zero) }`)
const [ALT, CONTROL, SPACE] = [0x12, 0x11, 0x20]
/** Brings the window of a process to the front. Windows lets only a program do that from which the last input came. */
const front = (id: number | undefined, how = 9): Promise<string> =>
  shell(`$window = [Native.Screen]::Of(${id ?? 0}); [Native.Screen]::ShowWindow($window, ${how}) | Out-Null; [Native.Screen]::mouse_event(1, 0, 0, 0, [UIntPtr]::Zero); [Native.Screen]::SetForegroundWindow($window) | Out-Null; if ([Native.Screen]::IsIconic($window)) { throw 'The window is still minimised' }`)
const inFront = (): Promise<string> =>
  shell(`$owner = [uint32]0; [Native.Screen]::GetWindowThreadProcessId([Native.Screen]::GetForegroundWindow(), [ref]$owner) | Out-Null; (Get-Process -Id $owner).ProcessName`).catch(() => 'nothing')

// -- the processor ---------------------------------------------------------------------------

interface Process { ProcessId: number; ParentProcessId: number; Name: string; CommandLine: string | null; KernelModeTime: number; UserModeTime: number }
interface Used { at: number; by: Record<string, number> }

const NAMES: Record<string, string> = { 'NEXUS.exe': 'shell', 'nexus-service.exe': 'service', 'llama-server.exe': 'engine' }

/** The processor time so far, in seconds, of the program and of everything it started, by what each one is for. */
async function used(): Promise<Used> {
  const said = await shell(`@{ at = [DateTime]::UtcNow.Ticks / 1e7; all = @(Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId, Name, CommandLine, KernelModeTime, UserModeTime) } | ConvertTo-Json -Depth 3 -Compress`)
  const { at, all } = JSON.parse(said) as { at: number; all: Process[] }
  const mine = new Set([child.pid])
  for (let before = 0; before !== mine.size;) {
    before = mine.size
    for (const one of all) if (mine.has(one.ParentProcessId)) mine.add(one.ProcessId)
  }
  const by: Record<string, number> = {}
  for (const one of all) {
    if (!mine.has(one.ProcessId)) continue
    const type = /--type=([\w-]+)/.exec(one.CommandLine ?? '')?.[1]
    const name = one.Name === 'msedgewebview2.exe' ? `web view, ${type ?? 'browser'}` : (NAMES[one.Name] ?? one.Name)
    by[name] = (by[name] ?? 0) + (one.KernelModeTime + one.UserModeTime) / 1e7
  }
  return { at, by }
}

/** What was used between two looks, in percent of one core: together, by the web view alone, and by each part. */
function between(before: Used, after: Used): { of_the_whole_processor: number; of_one_core: number; of_that_the_web_view: number; share: Record<string, number> } {
  const share: Record<string, number> = {}
  let [sum, web] = [0, 0]
  for (const [name, total] of Object.entries(after.by)) {
    const part = (100 * (total - (before.by[name] ?? 0))) / (after.at - before.at)
    sum += part
    if (name.startsWith('web view')) web += part
    if (part >= 0.05) share[name] = Number(part.toFixed(1))
  }
  return { of_the_whole_processor: Number((sum / cores).toFixed(2)), of_one_core: Number(sum.toFixed(1)), of_that_the_web_view: Number(web.toFixed(1)), share }
}

// -- the pages -------------------------------------------------------------------------------

interface Target { type: string; url: string; webSocketDebuggerUrl: string }
type Name = 'main' | 'small'

async function page(name: Name): Promise<Target | undefined> {
  const all = (await (await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(20_000) })).json()) as Target[]
  return all.find(({ type, url }) => type === 'page' && url.startsWith('http') && (name === 'small' ? url.includes('?overlay') : !/\?(overlay|ring)/.test(url)))
}

/** Lets a page work something out, and leaves it alone again: nothing stays connected while a state is measured. */
async function ask<T>(name: Name, script: string): Promise<T> {
  const found = await page(name)
  if (!found) throw new Error(`There is no ${name} window`)
  const line = new WebSocket(found.webSocketDebuggerUrl)
  try {
    return await new Promise<T>((done, fail) => {
      const late = setTimeout(() => fail(new Error(`The ${name} window did not answer`)), 30_000)
      const params = { expression: script, awaitPromise: true, returnByValue: true, userGesture: true }
      line.onopen = () => line.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params }))
      line.onclose = () => fail(new Error(`The ${name} window is gone`))
      line.onmessage = ({ data }) => {
        const said = JSON.parse(String(data)) as { id?: number; result?: { result: { value: T }; exceptionDetails?: { exception?: { description?: string } } } }
        if (said.id !== 1) return
        clearTimeout(late)
        if (said.result && !said.result.exceptionDetails) done(said.result.result.value)
        else fail(new Error(said.result?.exceptionDetails?.exception?.description ?? 'The page refused'))
      }
    })
  } finally {
    line.close()
  }
}

const click = (name: Name, button: string): Promise<boolean> =>
  until(`the button ${button}`, () => ask<boolean>(name, `(() => { const found = document.querySelector('button[aria-label="${button}"], button[title="${button}"]'); found?.click(); return Boolean(found) })()`))

/** What a page itself knows: whether it is seen, how many turns it gets to draw in a second, and what draws the core. */
const LOOK = `(async () => {
  let turns = 0
  const count = () => { turns += 1; running = requestAnimationFrame(count) }
  let running = requestAnimationFrame(count)
  await new Promise((done) => setTimeout(done, 4000))
  cancelAnimationFrame(running)
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches
  return { seen: document.visibilityState, focus: document.hasFocus(), turns: Math.round(turns / 4), core: document.querySelector('[data-renderer]')?.dataset.renderer ?? 'none', still }
})()`

/** From the call to the first picture, in milliseconds. */
async function awake(name: Name, call: () => Promise<unknown>): Promise<number> {
  const began = performance.now()
  await call()
  await until(`the ${name} window to draw`, () => ask<boolean>(name, `document.visibilityState === 'visible' && new Promise((done) => { requestAnimationFrame(() => done(true)); setTimeout(() => done(false), 400) })`))
  return Math.round(performance.now() - began)
}

// -- what is measured ------------------------------------------------------------------------

const results: Record<string, unknown>[] = []
const about: Record<string, unknown> = { processors: cores, model: cpus()[0]?.model, seconds }
function note(row: Record<string, unknown>): void {
  results.push(row)
  say(JSON.stringify(row))
}

/** Leave it alone for a while in the state it is in, and write down what that cost. */
async function measure(state: string): Promise<void> {
  await pause(3000)
  const pages: Record<string, unknown> = {}
  for (const name of ['main', 'small'] as const) if (await page(name)) pages[name] = await ask(name, LOOK).catch((error: unknown) => String(error))
  const before = await used()
  await pause(seconds * 1000)
  note({ state, ...between(before, await used()), in_front: await inFront(), pages })
}

interface News { type: string; data: { text?: string; again?: boolean; role?: string } }

try {
  await until('the main window', () => page('main'))
  await until('the page of the main window', () => ask<boolean>('main', `Boolean(document.querySelector('h1, [data-core]'))`))
  const service = await until('the service', () => ask<{ port: number; token: string }>('main', `__TAURI_INTERNALS__.invoke('connection')`))
  const base = `127.0.0.1:${service.port}/api`
  const api = async <T>(method: string, path: string, body?: object): Promise<T> => {
    const headers = { authorization: `Bearer ${service.token}`, 'content-type': 'application/json' }
    const answer = await fetch(`http://${base}${path}`, { method, headers, signal: AbortSignal.timeout(60_000), ...(body ? { body: JSON.stringify(body) } : {}) })
    if (!answer.ok) throw new Error(`${method} ${path}: ${answer.status} ${await answer.text()}`)
    return (await answer.json()) as T
  }
  about['version'] = (await until('the service to answer', () => api<{ version: string }>('GET', '/state'))).version
  about['graphics'] = await ask('main', `(() => { const gl = document.createElement('canvas').getContext('webgl2'); const info = gl?.getExtension('WEBGL_debug_renderer_info'); return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : 'none' })()`)
  about['window'] = await ask('main', '[innerWidth, innerHeight, devicePixelRatio]')
  console.log(JSON.stringify(about))

  /** The model writes a long answer, and only the time in which it writes is counted. */
  const think = async (state: string): Promise<void> => {
    const line = new WebSocket(`ws://${base}/events`, ['nexus', service.token])
    try {
      await new Promise((done, fail) => { line.onopen = done; line.onerror = fail })
      const began = performance.now()
      let [first, last, letters, pieces] = [0, 0, 0, 0]
      let [started, ended] = [(): void => undefined, (): void => undefined]
      const writing = new Promise<void>((done) => { started = done })
      const written = new Promise<void>((done) => { ended = done })
      line.onmessage = ({ data }) => {
        const news = JSON.parse(String(data)) as News
        if (news.type === 'answer.piece' && !news.data.again) {
          last = performance.now()
          if (first) letters += news.data.text?.length ?? 0
          else first = last
          pieces += 1
          started()
        } else if (news.type === 'message.added' && news.data.role === 'nexus') {
          started()
          ended()
        }
      }
      await api('POST', '/orders', { text: 'Explain in about four hundred words how a refrigerator keeps food cold. Whole sentences, no list.' })
      await Promise.race([writing, pause(300_000)])
      const before = await used()
      await Promise.race([written, pause(300_000)])
      const time = (last - first) / 1000
      note({ state, ...between(before, await used()), first_word_seconds: Number(((first - began) / 1000).toFixed(1)), wrote_seconds: Number(time.toFixed(1)), letters_a_second: Number((letters / time).toFixed(1)), pieces_a_second: Number((pieces / time).toFixed(1)) })
    } finally {
      line.close()
    }
  }

  // Past the questions of the first run, and through the moments after the start. The mouse stays out of the way: a
  // small window that comes up under it does not leave.
  await shell('[Native.Screen]::SetCursorPos(0, 0) | Out-Null')
  await api('PATCH', '/settings', { interface: { name: 'Somebody' }, trust: 'full', trust_chosen: true })
  await ask('main', 'location.reload()').catch(() => undefined)
  const first: unknown[] = []
  for (let before = await used(), turn = 0; turn < 12; turn += 1) {
    await pause(5000)
    const after = await used()
    first.push([between(before, after).of_one_core, await ask('main', `document.querySelector('[data-renderer]')?.dataset.renderer ?? 'none'`).catch(() => 'no answer')])
    before = after
  }
  note({ state: 'the first minute on the Center, every five seconds', of_one_core: first })
  await front(child.pid)
  await measure('in front, on the Center')

  const other = spawn('pwsh', encoded(OTHER), { stdio: 'ignore', windowsHide: true })
  await until('another program', async () => (await shell(`[Native.Screen]::Of(${other.pid ?? 0})`)) !== '0')
  await front(other.pid, 3)
  await measure('behind another program that covers it')
  other.kill()

  await front(child.pid)
  await click('main', 'Minimise')
  await measure('minimised')
  note({ state: 'called back from being minimised', first_picture_ms: await awake('main', () => front(child.pid)) })
  await click('main', 'Settings')
  await measure('in front, on the Settings')
  await click('main', 'Center')

  if (rest.includes('--think')) {
    await api('POST', '/downloads/mind-quick')
    await until('the model', async () => (await api<{ id: string; state: string }[]>('GET', '/downloads')).find(({ id }) => id === 'mind-quick')?.state === 'ready', 900)
    await api('PATCH', '/settings', { model: { provider: 'local', url: '', name: 'mind-quick' } })
    // It reads its instructions once, and is let go again.
    await until('the model to read its instructions', async () => 'engine' in (await used()).by)
    await until('the model to rest', async () => !('engine' in (await used()).by), 600)
    await think('the model writes, the window in front on the Center')
    await measure('the model has written and waits, the window in front')
  }

  // The small window is called with its keys and asked something. It leaves by itself.
  await press(CONTROL, ALT, SPACE)
  await until('the small window', () => page('small'))
  await pause(4000)
  await api('POST', '/orders', { text: 'what time is it?' })
  await until('the small window to leave', () => ask<boolean>('small', `document.querySelector('[data-overlay]')?.dataset.overlay === 'away'`))
  await ask('main', `document.querySelector('button[aria-label="Close to the tray"]').click()`).catch(() => undefined)
  await until('the main window to close', async () => !(await page('main')))
  await measure('closed, near the clock, the small window has been used')
  if (rest.includes('--think')) await think('the model writes, every window closed')
  note({ state: 'the small window called again', first_picture_ms: await awake('small', () => press(CONTROL, ALT, SPACE)) })
} catch (error) {
  process.exitCode = 1
  say(words(error))
  say(await shell(`Get-Process NEXUS, msedgewebview2, nexus-service, pwsh -ErrorAction SilentlyContinue | ForEach-Object { "$($_.Id) $($_.ProcessName) window $($_.MainWindowHandle) hung $([Native.Screen]::IsHungAppWindow($_.MainWindowHandle)) $($_.CPU) s" }`).catch(String))
} finally {
  writeFileSync('cost.json', JSON.stringify({ ...about, results }, null, 2))
  child.kill()
  await shell(`Remove-ItemProperty '${KEY}' -Name 'NEXUS.exe' -ErrorAction SilentlyContinue`).catch(say)
  await animations(0).catch(say)
  windows.kill()
}
process.exit()
