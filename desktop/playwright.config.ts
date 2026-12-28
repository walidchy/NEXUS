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
  // The journeys follow one another in one home folder, so a second try would begin where the first one failed.
  retries: 0,
  reporter: process.env['CI'] ? [['github'], ['list']] : 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1360, height: 860 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    // Every address in the journeys is on this machine. A proxy of the machine has no business with them.
    launchOptions: process.env['CHROME'] ? { executablePath: process.env['CHROME'], args: ['--no-sandbox', '--no-proxy-server'] } : { args: ['--no-proxy-server'] },
  },
  webServer: {
    command: `node e2e/home.mjs && ${python} -m nexus serve --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/`,
    timeout: 60_000,
    // NEXUS then stops what it started, as it does when its window closes.
    gracefulShutdown: { signal: 'SIGTERM', timeout: 15_000 },
    // Nothing of the journeys leaves this machine: there is nobody at this address to take it out.
    env: { HTTPS_PROXY: 'http://127.0.0.1:9', https_proxy: 'http://127.0.0.1:9', NO_PROXY: '127.0.0.1,localhost', no_proxy: '127.0.0.1,localhost', NEXUS_TOKEN: TOKEN, NEXUS_HOME: 'test-results/home/data', HOME: `${process.cwd()}/test-results/home`, USERPROFILE: `${process.cwd()}/test-results/home`, PYTHON_KEYRING_BACKEND: 'keyring.backends.fail.Keyring' },
  },
})
