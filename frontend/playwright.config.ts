import { defineConfig } from '@playwright/test';

/** Port from config/test.yml. e2e/all.zsh sets another for each server that it runs. */
const PORT = process.env.CANDIDATUS_E2E_PORT ?? '8022';
const ORIGIN = `http://127.0.0.1:${PORT}`;

export default defineConfig({
  testDir: 'e2e',
  outputDir: `test-results/${PORT}`,
  timeout: 60_000,
  workers: 1, // The tests share one database, and the first expects it to be empty.
  expect: { timeout: 5_000 },
  use: { actionTimeout: 5_000, baseURL: `${ORIGIN}/candidatus/`, screenshot: 'only-on-failure' },
  webServer: { command: process.env.CANDIDATUS_E2E_BUILT ? './e2e/server.zsh' : 'npm run build && ./e2e/server.zsh', url: `${ORIGIN}/health`, reuseExistingServer: false, timeout: 60_000 },
});
