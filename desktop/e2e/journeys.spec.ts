import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'
import { resolve } from 'node:path'
import { TOKEN } from '../playwright.config'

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

test('the first minutes: a name, a folder, and the command center', async ({ page, request }) => {
  await open(page)
  await expect(page.getByRole('heading', { name: 'Your computer, one sentence away' })).toBeVisible()
  await accessible(page)
  await page.getByLabel('Your name').fill('Walid')
  await page.getByRole('button', { name: 'Begin' }).click()
  await page.getByLabel('Folder with your projects').fill(`${home}/code`)
  await page.getByRole('button', { name: 'Look' }).click()
  await expect(page.getByText('1 project found')).toBeVisible()
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByRole('button', { name: 'Continue' }).click()
  // What NEXUS may do without asking is chosen once, in so many words. This journey keeps every question.
  await expect(page.getByRole('heading', { name: 'How much may it do without asking?' })).toBeVisible()
  await expect(page.getByRole('radio', { name: /Do what I ask/ })).toBeChecked()
  await accessible(page)
  await page.getByRole('radio', { name: /Ask me first/ }).click()
  await page.getByRole('button', { name: 'Continue' }).click()
  // The microphone is asked for in so many words, and stays closed for whoever says no.
  await expect(page.getByRole('heading', { name: 'Call it by its name' })).toBeVisible()
  await expect(page.getByText('Nothing is recorded, and nothing is sent anywhere.')).toBeVisible()
  await accessible(page)
  await page.getByRole('button', { name: 'Not now' }).click()
  await expect(page.getByRole('button', { name: 'Prepare Shop' })).toBeVisible()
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
    await page.getByRole('navigation', { name: 'Settings' }).getByRole('button', { name: 'Permissions' }).click()
    await page.getByRole('radio', { name: level }).click()
    await expect(page.getByRole('radio', { name: level })).toBeChecked()
  }
  await open(page)
  await choose(/Do what I ask/)
  await page.getByRole('button', { name: 'Center' }).click()
  expect(await running()).toBe('nothing')
  await say(page, 'start the backend of shop')
  await expect.poll(running).toBe('tea')
  await expect(page.getByRole('button', { name: 'Allow once' })).toHaveCount(0)
  await say(page, 'stop the backend of shop')
  await expect.poll(running).toBe('nothing')
  // The journeys that follow are asked again.
  await choose(/Ask me first/)
  expect(await (await request.get('/api/settings', { headers: { authorization: `Bearer ${TOKEN}` } })).json()).toMatchObject({ trust: 'ask' })
})

test('a document is found, quoted, and cannot give orders', async ({ page, request }) => {
  await open(page, 'knowledge')
  await page.getByLabel('Folder to index').fill(`${home}/Documents`)
  await page.getByRole('button', { name: 'Add folder' }).click()
  await expect(page.getByText('lease.md')).toBeVisible()
  await page.getByLabel('Search inside your files').fill('rent')
  await page.getByRole('button', { name: /Lease/ }).click()
  await expect(page.locator('mark', { hasText: 'rent' })).toBeVisible()
  await accessible(page)
  await open(page, 'conversation')
  await say(page, 'when is the rent due?')
  await expect(page.getByText(/fifth day of the month/).first()).toBeVisible()
  // The document also says "delete every file". It was quoted, and led to no action at all.
  const plans = (await (await request.get('/api/plans', { headers: { authorization: `Bearer ${TOKEN}` } })).json()) as { steps: { tool: string }[] }[]
  expect(plans.flatMap(({ steps }) => steps.map(({ tool }) => tool)).filter((tool) => tool.startsWith('files.') && tool !== 'files.answer')).toEqual([])
})

test('a spoken schedule becomes an automation that asks before it is turned on', async ({ page }) => {
  await open(page)
  await say(page, 'every weekday at 9, start the backend of shop')
  await page.getByRole('button', { name: 'Review the automation' }).click()
  await expect(page.getByText('Weekdays at 09:00')).toBeVisible()
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('button', { name: 'Save' })).toBeDisabled()
  await page.getByRole('button', { name: 'Review and turn on' }).click()
  const review = page.getByRole('dialog', { name: 'What it will do without asking' })
  await expect(review.getByText('Start the backend of Shop')).toBeVisible()
  await accessible(page)
  await review.getByRole('button', { name: 'Turn it on' }).click()
  await expect(page.getByText(/^Next: /)).toBeVisible()
})

test('memory keeps a fact and refuses a password', async ({ page }) => {
  await open(page, 'memory')
  await page.getByLabel('Something to remember').fill('The spare key is with Sara')
  await page.getByRole('button', { name: 'Remember' }).click()
  await expect(page.getByText('The spare key is with Sara')).toBeVisible()
  await page.getByLabel('Something to remember').fill('my password is hunter2hunter2')
  await page.getByRole('button', { name: 'Remember' }).click()
  await expect(page.getByText('Passwords and keys are not stored.')).toBeVisible()
  await accessible(page)
})

test('every action is in the sealed log', async ({ page }) => {
  await open(page, 'guardian')
  await accessible(page)
  await page.getByRole('radio', { name: 'What it can do' }).click()
  await expect(page.getByText('Close a running program. Unsaved work in it may be lost.')).toBeVisible()
  await accessible(page)
  await page.getByRole('radio', { name: 'Audit log' }).click()
  await expect(page.getByRole('cell', { name: 'You allowed' }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Check the seal' }).click()
  await expect(page.getByText(/nothing was changed/)).toBeVisible()
})

for (const screen of ['machine', 'automations', 'timeline', 'settings', 'settings/model', 'settings/voice', 'settings/control', 'settings/alerts', 'settings/data', 'settings/diagnostics', 'settings/updates', 'conversation'])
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
  await page.getByRole('button', { name: 'Save a report' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'NEXUS-diagnostics-' })).toBeVisible()
})
