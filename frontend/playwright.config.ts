import { defineConfig, devices } from '@playwright/test';

// Browser tests against a running RagNex: the web app, API, worker and data stores. See
// "Browser test" in docs/development.md. They don't start anything themselves.
export default defineConfig({
  testDir: './e2e',
  // Indexing runs in the worker; the test waits for it.
  timeout: 180_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  retries: 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});
