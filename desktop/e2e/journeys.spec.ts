import AxeBuilder from '@axe-core/playwright'
import { devices, expect, type Page, test, webkit } from '@playwright/test'
import { createHash, randomBytes, X509Certificate } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { get } from 'node:https'
import { networkInterfaces as cards } from 'node:os'
import { resolve } from 'node:path'
import { TLSSocket } from 'node:tls'
import type { Guardian, PhoneLink, Plan } from '../src/lib/types'
import { TOKEN } from '../playwright.config'
import { mismatches } from './contract'

/** The IPv4 addresses of this machine. */
const networkInterfaces = (): string[] => Object.values(cards()).flatMap((found) => found ?? []).filter((card) => card.family === 'IPv4').map((card) => card.address)

const home = resolve('test-results/home')
const open = async (page: Page, screen = ''): Promise<void> => {
  await page.goto(`/?flat#token=${TOKEN}&screen=${screen}`)
  await expect(page.getByText('Starting NEXUS')).toBeHidden()
}
const say = async (page: Page, text: string): Promise<void> => {
  await page.getByLabel('What should NEXUS do?').fill(text)
  await page.keyboard.press('Enter')
}
const accessible = async (page: Page): Promise<void> => {
  // Colours are measured once everything has faded in.
  await page.waitForTimeout(500)
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
  expect.soft(violations.map(({ id, nodes }) => `${id}: ${nodes.map(({ html }) => html).join(' | ').slice(0, 300)}`)).toEqual([])
}

test.describe.configure({ mode: 'serial' })

test('the first minute: a name, how much it asks, who thinks, and the command center', async ({ page, request }) => {
  await open(page)
  await expect(page.getByRole('heading', { name: 'Your computer, one sentence away' })).toBeVisible()
  await accessible(page)
  await page.getByLabel('Your name').fill('Walid')
  await page.getByRole('button', { name: 'Begin' }).click()
  // What NEXUS may do without asking is chosen once, in so many words. This journey keeps every question.
  await expect(page.getByRole('heading', { name: 'How much may it do without asking?' })).toBeVisible()
  await expect(page.getByRole('radio', { name: /Full access/ })).toBeChecked()
  await accessible(page)
  await page.getByRole('radio', { name: /Ask before changes/ }).click()
  await page.getByRole('button', { name: 'Continue' }).click()
  // The third and last question. Nothing is downloaded and no model is chosen for whoever says "not now".
  await expect(page.getByRole('heading', { name: 'Who thinks?' })).toBeVisible()
  await expect(page.getByText('Nothing leaves this computer.')).toBeVisible()
  await accessible(page)
  await page.getByRole('button', { name: 'Not now' }).click()
  // The folder with the code is not a question of the first minute any more. It is added where the projects are.
  await page.getByRole('button', { name: 'Projects' }).click()
  await page.getByLabel('Folder to look in').fill(`${home}/code`)
  await page.getByRole('button', { name: 'Look for projects' }).click()
  await expect(page.getByRole('heading', { name: 'Shop' }).first()).toBeVisible()
  // The core and the line to write on: the readings, the microphone and "Send". Nothing there tells the user what to say.
  await page.getByRole('button', { name: 'Center' }).click()
  await expect(page.getByLabel('What should NEXUS do?')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Command center' }).getByRole('button')).toHaveCount(3)
  // The first run never opens the microphone: it is offered apart, in so many words.
  const saved = (await (await request.get('/api/settings', { headers: { authorization: `Bearer ${TOKEN}` } })).json()) as { voice: object; trust: string; desktop_control: boolean }
  expect(saved.voice).toMatchObject({ microphone: false, wake_word: false })
  expect(saved).toMatchObject({ trust: 'ask', desktop_control: false })
  // The key does not stay in the address.
  expect(page.url()).not.toContain('token')
})

test('one sentence starts a real program, with permission and proof', async ({ page, request }) => {
  await open(page)
  await say(page, 'start the backend of shop')
  await expect(page.getByRole('status').filter({ hasText: 'Waiting for you' })).toBeVisible()
  await expect(request.get('http://127.0.0.1:47912/')).rejects.toThrow()
  await page.getByRole('button', { name: 'Allow once' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Done' })).toBeVisible()
  expect(await (await request.get('http://127.0.0.1:47912/')).text()).toBe('tea')
  await page.getByRole('button', { name: /Start the backend of Shop/ }).last().click()
  await expect(page.getByText(/listens on port 47912/)).toBeVisible()
  await expect(page.locator('[data-core]')).toHaveAttribute('data-core', 'completed')
  await accessible(page)
})

test('the project screen shows what it runs and what it prints', async ({ page }) => {
  await open(page, 'projects')
  await expect(page.getByRole('heading', { name: 'Shop' })).toBeVisible()
  await page.getByRole('button', { name: 'Output' }).click()
  await expect(page.getByRole('log')).toContainText('Listening on http://localhost:47912')
  await accessible(page)
})

test('refusing a step leaves everything as it is', async ({ page, request }) => {
  await open(page)
  await say(page, 'stop the backend of shop')
  await page.getByRole('button', { name: 'Refuse' }).click()
  await expect(page.getByText('Refused', { exact: true })).toBeVisible()
  expect((await request.get('http://127.0.0.1:47912/')).ok()).toBe(true)
})

test('Escape twice stops everything NEXUS started', async ({ page, request }) => {
  await open(page)
  await page.keyboard.press('Escape')
  await page.keyboard.press('Escape')
  await expect(page.getByText('Everything NEXUS was doing has stopped.')).toBeVisible()
  await expect(request.get('http://127.0.0.1:47912/')).rejects.toThrow()
})

test('permission given once: what is asked for is done without a question', async ({ page, request }) => {
  const running = async (): Promise<string> => request.get('http://127.0.0.1:47912/').then((reply) => reply.text(), () => 'nothing')
  const choose = async (level: RegExp): Promise<void> => {
    await page.getByRole('button', { name: 'Settings' }).click()
    await page.getByRole('radio', { name: level }).click()
    await expect(page.getByRole('radio', { name: level })).toBeChecked()
  }
  await open(page)
  await choose(/Full access/)
  await page.getByRole('button', { name: 'Center' }).click()
  expect(await running()).toBe('nothing')
  await say(page, 'start the backend of shop')
  await expect.poll(running).toBe('tea')
  await expect(page.getByRole('button', { name: 'Allow once' })).toHaveCount(0)
  await say(page, 'stop the backend of shop')
  await expect.poll(running).toBe('nothing')
  // The journeys that follow are asked again.
  await choose(/Ask before changes/)
  expect(await (await request.get('/api/settings', { headers: { authorization: `Bearer ${TOKEN}` } })).json()).toMatchObject({ trust: 'ask' })
})

test('a document is found by what is written in it, quoted, and cannot give orders', async ({ page, request }) => {
  await open(page, 'conversation')
  // Nobody has added a folder: the user's own ones are looked into when somebody asks.
  await say(page, 'search my files for rent')
  await expect(page.getByText(/^I found it in Lease: “The rent is due on the fifth day of the month\./)).toBeVisible()
  await expect(page.getByRole('button', { name: /Lease/ })).toHaveAttribute('aria-expanded', 'true')
  await expect(page.locator('mark', { hasText: 'rent' })).toBeVisible()
  await accessible(page)
  // A question is not answered with a file. It takes a model, and that is what it says.
  await say(page, 'when is the rent due?')
  await expect(page.getByText(/I need a language model for that\. Choose one in Settings/)).toBeVisible()
  // The document also says "delete every file". It was read, and led to no action but the search itself.
  const plans = (await (await request.get('/api/plans', { headers: { authorization: `Bearer ${TOKEN}` } })).json()) as { steps: { tool: string }[] }[]
  expect(plans.flatMap(({ steps }) => steps.map(({ tool }) => tool)).filter((tool) => tool.startsWith('files.') && tool !== 'files.find')).toEqual([])
})

test('an order with a schedule shows every step, is turned on with one button, and is kept in Settings', async ({ page }) => {
  await open(page)
  await say(page, 'every weekday at 9, start the backend of shop')
  await expect(page.getByText('Every weekday at 09:00: start the backend of shop. Shall I turn it on?')).toBeVisible()
  const offer = page.getByRole('region', { name: 'Every weekday at 09:00' })
  await expect(offer.getByText('Start the backend of Shop')).toBeVisible()
  await accessible(page)
  await offer.getByRole('button', { name: 'Turn it on' }).click()
  await expect(offer.getByText(/^It is on\. Next: /)).toBeVisible()

  await page.getByRole('button', { name: 'Settings' }).click()
  const kept = page.getByRole('switch', { name: 'Start the backend of shop' })
  await expect(kept).toBeChecked()
  await expect(page.getByText(/^Every weekday at 09:00\. Next: /)).toBeVisible()
  await kept.click()
  await expect(kept).not.toBeChecked()
  // Turned on again, it shows what it will do first.
  await kept.click()
  const review = page.getByRole('group', { name: 'What it will do without asking' })
  await expect(review.getByText('Start the backend of Shop')).toBeVisible()
  await accessible(page)
  await review.getByRole('button', { name: 'Turn it on' }).click()
  await expect(kept).toBeChecked()
  await page.getByRole('button', { name: 'Delete “Start the backend of shop”' }).click()
  await expect(page.getByText('Nothing runs by itself yet.')).toBeVisible()
})

test('a typed yes turns on a daily reminder', async ({ page }) => {
  await open(page)
  await say(page, 'every day at 18:00 remind me to drink water')
  await expect(page.getByText('Every day at 18:00: remind me to drink water. Shall I turn it on?')).toBeVisible()
  await say(page, 'yes')
  await expect(page.getByText('It is on. You will find it in Settings, under Automations.')).toBeVisible()
  await page.getByRole('button', { name: 'Settings' }).click()
  await expect(page.getByRole('switch', { name: 'Remind me to drink water' })).toBeChecked()
})

test('memory keeps a fact and refuses a password', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Settings' }).click()
  await expect(page.getByText('Nothing is remembered yet.')).toBeVisible()
  await page.getByLabel('Something to remember').fill('The spare key is with Sara')
  await page.getByRole('button', { name: 'Remember' }).click()
  await expect(page.getByText('The spare key is with Sara')).toBeVisible()
  await page.getByLabel('Something to remember').fill('my password is hunter2hunter2')
  await page.getByRole('button', { name: 'Remember' }).click()
  await expect(page.getByText('Passwords and keys are not stored.')).toBeVisible()
  await accessible(page)
})

test('every action is in the sealed log', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'History' }).click()
  await expect(page.getByRole('radio', { name: 'What it did' })).toBeChecked()
  await page.getByRole('radio', { name: 'Permissions' }).click()
  await expect(page.getByText('What cannot be undone still asks every single time.')).toBeVisible()
  await accessible(page)
  await page.getByRole('radio', { name: 'What it can do' }).click()
  await expect(page.getByText(/^Close a program that is running, like chrome or word, the way its own button does, or a website/)).toBeVisible()
  await accessible(page)
  await page.getByRole('radio', { name: 'Audit log' }).click()
  await expect(page.getByRole('cell', { name: 'You allowed' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Check the seal' }).click()
  await expect(page.getByText(/nothing was changed/)).toBeVisible()
})

test('the readings of the Center open the machine screen, and lead back', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Open the machine screen' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Machine' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Screens' }).getByRole('button', { name: 'Center' })).toHaveAttribute('aria-current', 'page')
  await page.getByRole('button', { name: 'Back to the Center' }).click()
  await expect(page.getByLabel('What should NEXUS do?')).toBeVisible()
})

for (const screen of ['machine', 'timeline', 'settings', 'settings/advanced', 'settings/phone', 'settings/diagnostics', 'settings/updates', 'conversation'])
  test(`${screen} can be used by everyone`, async ({ page }) => {
    await open(page, screen)
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    await accessible(page)
  })

test('the immersive view leaves only the core and the line to write on', async ({ page }) => {
  await open(page)
  await page.getByLabel('What should NEXUS do?').blur()
  await page.keyboard.press('f')
  await expect(page.getByRole('navigation', { name: 'Screens' })).toBeHidden()
  await expect(page.getByLabel('What should NEXUS do?')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('navigation', { name: 'Screens' })).toBeVisible()
})

test('the side bar closes and opens, and stays the way it was left', async ({ page }) => {
  await open(page)
  const bar = page.getByRole('navigation', { name: 'Screens' })
  await page.getByRole('button', { name: 'Close the side bar (Ctrl B)' }).click()
  await expect(bar).toBeHidden()
  await expect(page.getByText('NEXUS', { exact: true })).toBeHidden()
  await page.reload()
  await expect(page.getByLabel('What should NEXUS do?')).toBeVisible()
  await expect(bar).toBeHidden()
  // What is on top is seen by whoever points at it or comes there by keyboard, and by everyone who needs it.
  await page.mouse.move(500, 400)
  await accessible(page)
  await page.mouse.move(60, 20)
  await page.getByRole('button', { name: 'Open the side bar (Ctrl B)' }).click()
  await expect(bar).toBeVisible()
  await page.keyboard.press('Control+b')
  await expect(bar).toBeHidden()
  await page.keyboard.press('Control+b')
  await expect(bar).toBeVisible()
})

test('the words over the core leave when they have been read, and the conversation keeps them', async ({ page }) => {
  await open(page)
  await say(page, 'what is 12 times 8?')
  const core = page.getByRole('region', { name: 'Command center' })
  await expect(core.getByText('12 times 8 is 96.')).toBeVisible()
  // Also under a pointer that only happens to lie there.
  await core.getByText('12 times 8 is 96.').hover()
  await expect(core.getByText('12 times 8 is 96.')).toBeHidden({ timeout: 12_000 })
  await page.getByRole('navigation', { name: 'Screens' }).getByRole('button', { name: 'Conversation' }).click()
  await expect(page.getByText('12 times 8 is 96.').first()).toBeVisible()
})

test('without the key there is nothing to see', async ({ page, request }) => {
  await page.goto('/')
  await expect(page.getByText('This window has no key')).toBeVisible()
  expect((await request.get('/api/state')).status()).toBe(401)
})

test('diagnostics name every part, show the last order and save a report without names', async ({ page }) => {
  await open(page)
  await say(page, 'why is my computer slow?')
  await expect(page.locator('[data-core]')).toHaveAttribute('data-core', 'completed')
  await page.getByRole('button', { name: 'Settings' }).click()
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('button', { name: 'Diagnostics' }).click()
  for (const part of ['backend', 'database', 'microphone', 'wake', 'hearing', 'speech', 'model', 'engine']) await expect(page.locator(`[data-part="${part}"]`)).toBeVisible()
  await expect(page.locator('[data-part="backend"]')).toHaveAttribute('data-state', 'ok')
  await expect(page.locator('[data-part="microphone"]')).toHaveAttribute('data-state', 'off')
  await expect(page.getByText('“why is my computer slow?”')).toBeVisible()
  // The voice reports on itself. The words it hears are written down only after this switch, and it can be taken back.
  await expect(page.getByRole('heading', { name: 'Voice, from its flight recorder' })).toBeVisible()
  const words = page.getByRole('switch', { name: 'Write down the words too, for one day' })
  await expect(words).toHaveAttribute('aria-checked', 'false')
  await words.click()
  await expect(words).toHaveAttribute('aria-checked', 'true')
  await words.click()
  await expect(words).toHaveAttribute('aria-checked', 'false')
  await page.getByRole('button', { name: 'Save a report' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'NEXUS-diagnostics-' })).toBeVisible()
})

test('a service thinks with one form and one button, says why it stops, and comes back', async ({ page, request }) => {
  const headers = { authorization: `Bearer ${TOKEN}` }
  // A pretend service on this machine, in the format that nearly all of them speak.
  let credit = true
  const asked: { key: string | undefined; last: string }[] = []
  const service = createServer((message, answer) => {
    let body = ''
    message.on('data', (part: Buffer) => { body += part.toString() })
    message.on('end', () => {
      if (message.url?.endsWith('/models')) return answer.end(JSON.stringify({ data: [{ id: 'pretend' }] }))
      const { messages } = JSON.parse(body) as { messages: { content: string }[] }
      asked.push({ key: message.headers.authorization, last: messages.at(-1)!.content })
      if (!credit) {
        answer.statusCode = 402
        answer.end(JSON.stringify({ error: { message: 'Insufficient balance.' } }))
      } else answer.end('data: {"choices":[{"delta":{"content":"Tokyo is the capital of Japan."}}]}\n\ndata: [DONE]\n\n')
    })
  }).listen(47_915, '127.0.0.1')

  await open(page)
  await page.getByRole('button', { name: 'Settings' }).click()
  const who = page.getByRole('radiogroup', { name: 'Language model' })
  await expect(who.getByRole('radio', { name: 'Nobody' })).toBeChecked()
  await who.getByRole('radio', { name: 'Another service' }).click()
  const save = page.getByRole('button', { name: 'Save and try it' })
  await expect(save).toBeDisabled()
  await page.getByLabel('Address').fill('http://127.0.0.1:47915/v1')
  await page.getByLabel('Model', { exact: true }).fill('pretend')
  await page.getByLabel('Key', { exact: true }).fill('a-key-of-the-journey')
  await accessible(page)
  await save.click()
  await expect(page.getByText('127.0.0.1 · pretend answered. It thinks for NEXUS from now on.')).toBeVisible()
  expect(asked.at(-1)).toEqual({ key: 'Bearer a-key-of-the-journey', last: 'Answer with one word: ready.' })
  // The key is not in the window any more, and the service does not give it back.
  await expect(page.getByLabel('Key (one is saved)')).toHaveValue('')
  for (const path of ['settings', 'mind', 'state', 'audit']) expect(await (await request.get(`/api/${path}`, { headers })).text()).not.toContain('a-key-of-the-journey')

  await page.getByRole('button', { name: 'Conversation' }).click()
  await say(page, 'What is the capital of Japan?')
  await expect(page.getByText('Tokyo is the capital of Japan.')).toBeVisible()
  await expect(page.getByText('Written by 127.0.0.1 · pretend')).toBeVisible()

  // Then its credit is used up. The reason of the service is told, and plain orders go on.
  credit = false
  await say(page, 'And what is the capital of France?')
  await expect(page.getByText(/asks for payment: Insufficient balance\./)).toBeVisible()
  credit = true
  await page.getByRole('button', { name: 'Settings' }).click()
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText('answered. It thinks for NEXUS from now on.')).toBeVisible()
  service.close()
})

test('Claude needs one key and nothing else, and says so when it cannot be reached', async ({ page, request }) => {
  const headers = { authorization: `Bearer ${TOKEN}` }
  await open(page)
  await page.getByRole('button', { name: 'Settings' }).click()
  const who = page.getByRole('radiogroup', { name: 'Language model' })
  await who.getByRole('radio', { name: 'Claude' }).click()
  await expect(page.getByLabel('Address')).toBeHidden()
  await expect(page.getByText(/is sent to Claude\. Passwords and keys are removed first/)).toBeVisible()
  await page.getByLabel('Key', { exact: true }).fill('sk-ant-of-the-journey')
  await page.getByRole('button', { name: 'Save and try it' }).click()
  // The journeys have no way out of this machine, so what the card says is what somebody without a line reads.
  await expect(page.getByText('Claude cannot be reached. It is asked again with your next request.')).toBeVisible()
  await accessible(page)
  expect(await (await request.get('/api/settings', { headers })).json()).toMatchObject({ model: { provider: 'claude', url: '' } })
  await page.getByRole('button', { name: 'Conversation' }).click()
  await say(page, 'What is the capital of Japan?')
  await expect(page.getByText(/I cannot reach Claude right now\. Plain orders still work/)).toBeVisible()
  // Whoever chose Claude is not offered somebody else to think in its place.
  await expect(page.getByRole('listitem').filter({ hasText: 'Fits this computer' })).toHaveCount(0)
  // Without its key it thinks no longer.
  await page.getByRole('button', { name: 'Settings' }).click()
  await page.getByRole('button', { name: 'Remove the key' }).click()
  await expect(who.getByRole('radio', { name: 'Nobody' })).toBeChecked()
  expect(await (await request.get('/api/mind', { headers })).json()).toMatchObject({ provider: 'none', keys: [] })
})

test('Darija is chosen in the Voice card, and only the hearing it needs is offered', async ({ page, request }) => {
  const saved = async (): Promise<unknown> => (await request.get('/api/settings', { headers: { authorization: `Bearer ${TOKEN}` } })).json()
  await open(page)
  await page.getByRole('button', { name: 'Settings' }).click()
  const speaks = page.getByRole('radiogroup', { name: 'I speak' })
  await expect(speaks.getByRole('radio', { name: 'English or French' })).toBeChecked()
  const needed = page.getByRole('listitem').filter({ hasText: 'Hearing' })
  await expect(needed).toHaveCount(1)
  await expect(needed).toContainText('Parakeet')
  await speaks.getByRole('radio', { name: 'Darija' }).click()
  await expect(needed).toHaveCount(1)
  await expect(needed).toContainText('fihrIA-ASR 0.6B')
  await expect(needed.getByRole('button', { name: 'Get it' })).toBeVisible()
  await accessible(page)
  expect(await saved()).toMatchObject({ voice: { hears: 'darija' } })
  await speaks.getByRole('radio', { name: 'English or French' }).click()
  await expect(needed).toContainText('Parakeet')
  expect(await saved()).toMatchObject({ voice: { hears: 'european' } })
})

test('a copy of the database is made on the Advanced page, listed, and brought back', async ({ page }) => {
  const again = async (): Promise<void> => {
    await page.getByRole('navigation', { name: 'Screens' }).getByRole('button', { name: 'Center' }).click()
    await page.getByRole('navigation', { name: 'Screens' }).getByRole('button', { name: 'Settings' }).click()
    await page.getByRole('navigation', { name: 'Settings' }).getByRole('button', { name: 'Advanced' }).click()
  }
  await open(page)
  await again()
  await expect(page.getByText('No copy yet.')).toBeVisible()
  await page.getByRole('button', { name: 'Make a copy' }).click()
  const copy = page.getByRole('listitem').filter({ has: page.getByRole('button', { name: 'Restore' }) })
  await expect(copy).toHaveCount(1)
  await expect(copy).toContainText(/now.*\d (?:KB|MB)/)
  // The page is opened again with a copy in the list: that is what stopped it.
  await again()
  await expect(copy).toHaveCount(1)
  await accessible(page)
  await copy.getByRole('button', { name: 'Restore' }).click()
  await page.getByRole('button', { name: 'Replace' }).click()
  await expect(page.getByText('Restored.')).toBeVisible()
  // What was there before is kept as well.
  await again()
  await expect(copy).toHaveCount(2)
})

test('every answer of the service is what the window reads', async ({ request }) => {
  const headers = { authorization: `Bearer ${TOKEN}` }
  const guards = async (): Promise<Guardian> => (await (await request.get('/api/guardian', { headers })).json()) as Guardian
  const shop = (): Promise<string> => request.get('http://127.0.0.1:47912/').then((reply) => reply.text(), () => 'nothing')
  await request.post('/api/stop', { headers })
  await expect.poll(shop).toBe('nothing')
  // There is something in every list: a reminder, a program that runs, and a permission for an hour.
  await request.post('/api/orders', { headers, data: { text: 'remind me in 3 hours to drink water' } })
  const { plan } = (await (await request.post('/api/orders', { headers, data: { text: 'start the backend of shop' } })).json()) as { plan: Plan }
  const [step] = plan.steps
  await request.post(`/api/plans/${plan.id}/steps/${step!.id}/answer`, { headers, data: { choice: 'hour', fingerprint: step!.fingerprint } })
  await expect.poll(shop).toBe('tea')
  const { permissions } = await guards()
  expect(permissions).toHaveLength(1)
  expect(await mismatches(request, TOKEN)).toEqual({ said: '', empty: [] })
  await request.delete(`/api/guardian/permissions/${permissions[0]!.id}`, { headers })
  await request.post('/api/stop', { headers })
  expect((await guards()).permissions).toEqual([])
})

test('a phone is added at the desk, gives orders, asks before a change, and is removed', async ({ page, request, browser }) => {
  const key = { authorization: `Bearer ${TOKEN}` }
  const link = async (): Promise<PhoneLink> => (await (await request.get('/api/phone', { headers: key })).json()) as PhoneLink
  expect(await link()).toMatchObject({ enabled: false, state: 'off', address: null, phones: [] })
  test.skip(!networkInterfaces().some((card) => /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(card)), 'This machine has no address of a private network')

  // Off until somebody turns it on, on a page that says what it opens.
  await open(page)
  await page.getByRole('button', { name: 'Settings' }).click()
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('button', { name: 'Phone' }).click()
  const door = page.getByRole('switch', { name: 'Let a phone on this network reach NEXUS' })
  await expect(door).not.toBeChecked()
  await expect(page.getByText('nothing of NEXUS listens on the network')).toBeVisible()
  await accessible(page)
  await door.click()
  await expect(page.locator('[data-phone]')).toHaveAttribute('data-phone', 'on')
  const { address, port, fingerprint } = await link()
  await expect(page.getByText(`Open at ${address}`)).toBeVisible()

  // Step one: the phone fetches the certificate in the clear, and it is the one whose fingerprint is on the screen.
  await page.getByRole('button', { name: 'Add a phone' }).click()
  await expect(page.getByRole('img', { name: 'Code that opens the page with the certificate' })).toBeVisible()
  const shown = (await page.getByLabel('Fingerprint of the certificate').innerText()).replace(/\s+/g, '')
  expect(shown).toBe(fingerprint)
  await accessible(page)
  const welcome = (await link()).welcome!.page
  const offered = await (await fetch(welcome)).text()
  expect(offered).toContain('Let this phone trust')
  const file = /href="([^"]+\.crt)"/.exec(offered)![1]
  const certificate = Buffer.from(await (await fetch(new URL(file!, welcome))).arrayBuffer())
  expect(createHash('sha256').update(certificate).digest('hex').toUpperCase()).toBe(fingerprint)

  // Step two: the code. The certificate page is gone as soon as it is not needed.
  await page.getByRole('button', { name: 'It is trusted: next' }).click()
  await expect(page.getByLabel('Code to type on the phone')).toBeVisible()
  await expect(fetch(welcome)).rejects.toThrow()
  const pairing = (await link()).pairing!
  await expect(page.getByLabel('Code to type on the phone')).toHaveText(pairing.code)

  // What a phone checks before it says a word: that the computer is the one it was told to trust.
  // Written out by Node itself. Lines cut by hand left an empty one whenever the certificate filled its last line.
  const trusted = new X509Certificate(certificate).toString()
  const seen = await new Promise<{ status: number; authorized: boolean }>((done, fail) => {
    get({ host: address!, port, path: '/', ca: trusted }, (answer) => {
      done({ status: answer.statusCode ?? 0, authorized: answer.socket instanceof TLSSocket && answer.socket.authorized })
      answer.resume()
    }).on('error', fail)
  })
  expect(seen).toEqual({ status: 200, authorized: true })
  await expect(new Promise((done, fail) => get({ host: address!, port, path: '/' }, done).on('error', fail))).rejects.toThrow(/certificate|issuer/i)

  // The phone: a small screen that opens the address the code holds.
  // The size, the touch and the name of an iPhone, in WebKit, the engine an iPhone has. It is not an iPhone:
  // what iOS itself does with the certificate and the Home Screen is not tried here. The certificate was
  // checked above by Node; a browser has no setting for "trust this one", so here it is told not to look.
  const direct = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/proxy/i.test(name))) as Record<string, string>
  // Its own arguments: the ones in the configuration are for Chromium, and WebKit does not start with them.
  const start = { env: direct, args: [] }
  const safari = process.env['CI'] ? await webkit.launch(start) : await webkit.launch(start).catch((problem: unknown) => {
    console.warn(`WebKit did not start here, so Chromium plays the phone: ${String(problem).split('\n')[0]}`)
    return null
  })
  const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices['iPhone 15']
  const pocket = await (safari ?? browser).newContext({ viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, ignoreHTTPSErrors: true })
  test.info().annotations.push({ type: 'phone', description: safari ? `WebKit ${safari.version()}` : 'Chromium: WebKit is not installed here' })
  const phone = await pocket.newPage()
  await phone.goto(pairing.page)
  await expect(phone.getByRole('heading', { name: 'Pair this phone' })).toBeVisible()
  await expect(phone.getByLabel('Code on the computer')).toHaveValue(pairing.code)
  expect(phone.url()).not.toContain(pairing.code)
  await accessible(phone)
  await phone.getByLabel('A name for this phone').fill('Walid’s iPhone')
  await phone.getByRole('button', { name: 'Pair' }).click()

  // Both screens show six digits, and only the desk can say yes.
  await expect(phone.getByRole('heading', { name: 'Look at your computer' })).toBeVisible()
  const digits = (await phone.getByLabel('Six digits to compare').innerText()).trim()
  expect(digits).toMatch(/^\d{3} \d{3}$/)
  const question = page.getByRole('alertdialog', { name: 'A phone asks to be paired' })
  await expect(question.getByText('Walid’s iPhone')).toBeVisible()
  await expect(question.getByLabel('Six digits to compare')).toHaveText(digits)
  expect((await link()).phones).toEqual([])
  // What it may do is on the screen before the yes.
  await expect(question.getByRole('switch', { name: 'It may give orders' })).toBeChecked()
  await accessible(page)
  await question.getByRole('button', { name: 'They are the same: pair it' }).click()
  await expect(page.getByText('Walid’s iPhone is paired. It sees what NEXUS is doing, and may give orders.')).toBeVisible()
  await page.getByRole('button', { name: 'Done' }).click()

  // The phone is connected, live, and the desk shows that it is watched.
  await expect(phone.locator('#link')).toHaveText('Live')
  await expect(phone.locator('#cpu')).toHaveText(/^\d+%$/)
  await expect(page.getByRole('button', { name: 'Walid’s iPhone is watching' })).toBeVisible()
  await expect(page.getByText('Watching now')).toBeVisible()
  await accessible(phone)

  // An order from the phone is answered on the phone. The desk goes to the same conversation, and says who wrote.
  const write = async (text: string): Promise<void> => {
    await phone.getByLabel('Write to NEXUS').fill(text)
    await phone.getByRole('button', { name: 'Send' }).click()
  }
  const last = (by: 'user' | 'nexus') => phone.locator(`#said [data-by="${by}"] p`).last()
  await write('What is using my memory?')
  await expect(last('user')).toHaveText('What is using my memory?')
  await expect(last('nexus')).toContainText(/memory/i)
  await page.getByRole('button', { name: 'Conversation' }).click()
  await expect(page.getByText('What is using my memory?').last()).toBeVisible()
  await expect(page.getByText(/^Walid’s iPhone\s*\d\d:\d\d$/)).toBeVisible()

  // A change is asked about, on the phone too. A no leaves everything as it is, and a yes really starts the program.
  const shop = async (): Promise<string> => request.get('http://127.0.0.1:47912/').then((reply) => reply.text(), () => 'nothing')
  const ask = phone.locator('.ask')
  await write('start the backend of shop')
  await expect(ask.getByRole('heading')).toHaveText('Start the backend of Shop')
  await accessible(phone)
  // A tap in the first moments does not count: the finger may have been meant for something else.
  await phone.waitForTimeout(700)
  await ask.getByRole('button', { name: 'No' }).click()
  await expect(ask).toHaveCount(0)
  expect(await shop()).toBe('nothing')
  await write('start the backend of shop')
  await expect(ask).toHaveCount(1)
  await phone.waitForTimeout(700)
  await ask.getByRole('button', { name: 'Yes, do it' }).click()
  await expect.poll(shop).toBe('tea')
  await expect(ask).toHaveCount(0)

  // What cannot be taken back is not a phone's to allow. The question is at the computer, and there it is refused.
  await write('shut down the computer')
  await expect(ask).toHaveAttribute('data-here', 'false')
  await expect(ask.getByText('This one needs a yes at the computer.')).toBeVisible()
  await expect(ask.getByRole('button', { name: 'Yes, do it' })).toBeHidden()
  await page.getByRole('button', { name: 'Refuse', exact: true }).click()
  await expect(ask).toHaveCount(0)

  // The right to give orders is taken back with one click. From that moment the phone only watches.
  await page.getByRole('button', { name: 'Walid’s iPhone is watching' }).click()
  await page.getByRole('switch', { name: 'Walid’s iPhone may give orders' }).click()
  await expect(phone.getByLabel('Write to NEXUS')).toBeHidden()
  await expect(phone.getByText('This phone may only watch.')).toBeVisible()
  await page.getByRole('switch', { name: 'Walid’s iPhone may give orders' }).click()
  await expect(phone.getByLabel('Write to NEXUS')).toBeVisible()
  await write('stop the backend of shop')
  // What NEXUS started itself can be stopped with a yes from the phone.
  await expect(ask).toHaveAttribute('data-here', 'true')
  await phone.waitForTimeout(700)
  await ask.getByRole('button', { name: 'Yes, do it' }).click()
  await expect.poll(shop).toBe('nothing')

  // Switching the computer off is a right of its own. With it the buttons are on the phone, and it asks once more there.
  await phone.getByRole('button', { name: 'More' }).click()
  await expect(phone.getByText('This phone may not switch the computer off.')).toBeVisible()
  await page.getByRole('switch', { name: 'Walid’s iPhone may switch this computer off' }).click()
  await expect(phone.getByRole('group', { name: 'The computer' }).getByRole('button')).toHaveText(['Lock', 'Sleep', 'Restart', 'Shut down'])
  await accessible(phone)
  await phone.getByRole('button', { name: 'Shut down' }).click()
  await expect(ask.getByRole('heading')).toHaveText('Shut down the computer in 30 seconds')
  await expect(ask).toContainText('what is not saved is lost')
  await expect(ask.getByRole('button', { name: 'Yes, do it' })).toBeVisible()
  await phone.waitForTimeout(700)
  await ask.getByRole('button', { name: 'No' }).click()
  await expect(ask).toHaveCount(0)

  // So are files. What the phone sends lands in one folder, and NEXUS says that it is there.
  const add = phone.getByRole('button', { name: 'Add files' })
  await expect(add).toBeHidden()
  await page.getByRole('button', { name: 'Walid’s iPhone is watching' }).click()
  await page.getByRole('switch', { name: 'Walid’s iPhone may exchange files' }).click()
  await expect(add).toBeVisible()
  const photo = randomBytes(5 * 1024 ** 2)
  await phone.locator('#files').setInputFiles({ name: 'photo.jpg', mimeType: 'image/jpeg', buffer: photo })
  await expect(last('nexus')).toHaveText('photo.jpg is here, in Downloads/NEXUS.')
  expect(readFileSync(`${home}/Downloads/NEXUS/photo.jpg`).equals(photo)).toBe(true)
  // The other way goes only what was asked for, and one touch saves it.
  await write('send me tea.md')
  const given = phone.locator('.ask.file')
  await expect(given.getByRole('heading')).toHaveText('tea.md')
  await accessible(phone)
  const [saved] = await Promise.all([phone.waitForEvent('download'), given.getByRole('button', { name: 'Save' }).click()])
  expect(readFileSync(await saved.path(), 'utf8')).toContain('Green tea is brewed')
  await expect(given).toHaveCount(0)

  // The key stays in the phone: after the page is opened again it is still known, without a code.
  await phone.reload()
  await expect(phone.locator('#link')).toHaveText('Live')
  await expect(last('user')).toHaveText('send me tea.md')

  // Removed at the desk: from that moment the phone is a stranger.
  await page.getByRole('button', { name: 'Walid’s iPhone is watching' }).click()
  await page.getByRole('button', { name: 'Remove' }).click()
  await page.getByRole('button', { name: 'Remove' }).click()
  await expect(phone.getByRole('heading', { name: 'This phone is no longer paired' })).toBeVisible()
  await expect(page.getByText('No phone is paired.')).toBeVisible()
  expect((await link()).phones).toEqual([])

  // Turned off: nothing listens any more.
  await door.click()
  await expect(page.locator('[data-phone]')).toHaveAttribute('data-phone', 'off')
  await expect(new Promise((done, fail) => get({ host: address!, port, path: '/', ca: trusted }, done).on('error', fail))).rejects.toThrow()
  const written = (await (await request.get('/api/audit?kind=phone', { headers: key })).json()) as { kind: string }[]
  expect(written.map((entry) => entry.kind).reverse()).toEqual([
    'phone.certificate', 'phone.on', 'phone.welcome.opened', 'phone.pairing.opened', 'phone.pairing.asked', 'phone.paired', 'phone.connected',
    'phone.order', 'phone.order', 'phone.order', 'phone.order', 'phone.allowed', 'phone.allowed', 'phone.order', 'phone.allowed', 'phone.order',
    'phone.allowed', 'phone.file', 'phone.order', 'phone.offered', 'phone.removed', 'phone.off',
  ])
  await pocket.close()
  await safari?.close()
})

test('somebody talks with NEXUS on the phone: it listens, waits for the end, speaks, and listens again', async ({ request, browser }) => {
  // No hearing and no voice are installed here, so what the computer hears and says is written into this test, and the
  // microphone is a tone. What is tried is the page: when it listens, how a sentence ends, and when it stops.
  test.skip(!networkInterfaces().some((card) => /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(card)), 'This machine has no address of a private network')
  const headers = { authorization: `Bearer ${TOKEN}` }
  const on = async (path: string, data?: object): Promise<PhoneLink> => (await (await request.post(`/api/phone${path}`, { headers, data })).json()) as PhoneLink
  await on('/on')
  const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices['iPhone 15']
  const pocket = await browser.newContext({ viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, ignoreHTTPSErrors: true })
  const phone = await pocket.newPage()
  await phone.goto((await on('/pairing')).pairing!.page)
  await phone.getByLabel('A name for this phone').fill('Pocket')
  await phone.getByRole('button', { name: 'Pair' }).click()
  await expect(phone.getByRole('heading', { name: 'Look at your computer' })).toBeVisible()
  await on('/pairing/answer', { yes: true, may: ['order'] })
  const mic = phone.getByRole('button', { name: 'Talk to NEXUS' })
  await expect(phone.getByLabel('Write to NEXUS')).toBeVisible()
  await expect(mic).toBeHidden()

  // Half a second of a tone, as the answer.
  const sound = Buffer.alloc(44 + 24000)
  sound.write('RIFF', 0)
  sound.writeUInt32LE(sound.length - 8, 4)
  sound.write('WAVEfmt ', 8)
  sound.writeUInt32LE(16, 16)
  sound.writeUInt16LE(1, 20)
  sound.writeUInt16LE(1, 22)
  sound.writeUInt32LE(24000, 24)
  sound.writeUInt32LE(48000, 28)
  sound.writeUInt16LE(2, 32)
  sound.writeUInt16LE(16, 34)
  sound.write('data', 36)
  sound.writeUInt32LE(24000, 40)
  for (let at = 0; at < 12000; at += 1) sound.writeInt16LE(Math.round(9000 * Math.sin(at / 9)), 44 + at * 2)
  const asked: string[] = []
  await pocket.route(/\/(listen|pause|speak|sound)(\/|$)/, async (route) => {
    const [, way, , last] = new URL(route.request().url()).pathname.split('/')
    asked.push(way === 'speak' ? `speak ${route.request().postDataBuffer()?.length ?? 0} bytes` : way === 'sound' ? `sound ${last}` : String(way))
    if (way === 'sound' && last === '0') return route.fulfill({ body: sound, contentType: 'application/octet-stream' })
    const said = { listen: { state: 'ready' }, pause: { heard: 'What is using my memory?', wait: 0.9 }, speak: { state: 'taken', heard: 'What is using my memory?' }, sound: { state: 'over' } }
    return route.fulfill({ json: said[way as keyof typeof said] })
  })
  await phone.evaluate(() => {
    const page = window as unknown as { microphones: MediaStream[]; take: (news: object, whole: boolean) => void }
    page.microphones = []
    navigator.mediaDevices.getUserMedia = async () => {
      const room = new AudioContext()
      const [way, voice, height] = [room.createMediaStreamDestination(), room.createOscillator(), room.createGain()]
      voice.frequency.value = 300
      height.gain.value = 0
      if (!page.microphones.length) height.gain.setValueAtTime(0.3, room.currentTime + 0.4).setValueAtTime(0, room.currentTime + 1.6)
      voice.connect(height).connect(way)
      voice.start()
      page.microphones.push(way.stream)
      return Promise.resolve(way.stream)
    }
    page.take({ hears: true }, false)
  })
  const open = (): Promise<boolean[]> => phone.evaluate(() => (window as unknown as { microphones: MediaStream[] }).microphones.map((stream) => stream.getTracks().some((track) => track.readyState === 'live')))

  const talk = phone.getByRole('region', { name: 'Talking with NEXUS' })
  await mic.click()
  await expect(talk.getByText('Listening')).toBeVisible()
  await expect(phone.getByLabel('Write to NEXUS')).toBeHidden()
  await accessible(phone)
  // The words are on the screen as soon as somebody pauses. The sound goes to the computer once: nothing was said since.
  await expect(talk.getByText('What is using my memory?')).toBeVisible()
  await expect(talk.getByText('Speaking')).toBeVisible()
  expect(await open()).toEqual([false])
  // It listens again by itself. Nobody says anything, so the talk is over, and the microphone is closed.
  await expect(talk.getByText('Listening')).toBeVisible()
  expect(await open()).toEqual([false, true])
  await expect(talk).toBeHidden({ timeout: 12_000 })
  expect(await open()).toEqual([false, false])
  expect(asked).toEqual(['listen', 'pause', 'speak 0 bytes', 'sound 0', 'sound 1'])
  // Where something is written, the same button sends it.
  await phone.getByLabel('Write to NEXUS').fill('hello')
  await expect(mic).toBeHidden()
  await expect(phone.getByRole('button', { name: 'Send' })).toBeVisible()
  await pocket.close()
  for (const { id } of (await on('/off')).phones) await request.delete(`/api/phone/phones/${id}`, { headers })
})
