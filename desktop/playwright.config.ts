import { defineConfig, devices } from '@playwright/test'

export const PORT = 47_911
export const TOKEN = 'e2e-key-e2e-key-e2e-key-e2e-key-e2e-key'
const python = process.env['NEXUS_PYTHON'] ?? 'python'

/** The real service and the built window, with an empty home folder. */
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: false,
  workers: 1,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  retries: process.env['CI'] ? 1 : 0,
  reporter: process.env['CI'] ? [['github'], ['list']] : 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1360, height: 860 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    launchOptions: process.env['CHROME'] ? { executablePath: process.env['CHROME'], args: ['--no-sandbox'] } : {},
  },
  webServer: {
    command: `node e2e/home.mjs && ${python} -m nexus serve --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/`,
    timeout: 60_000,
    // NEXUS then stops what it started, as it does when its window closes.
    gracefulShutdown: { signal: 'SIGTERM', timeout: 15_000 },
    env: { NEXUS_TOKEN: TOKEN, NEXUS_HOME: 'test-results/home/data', HOME: `${process.cwd()}/test-results/home`, USERPROFILE: `${process.cwd()}/test-results/home`, PYTHON_KEYRING_BACKEND: 'keyring.backends.fail.Keyring' },
  },
})
