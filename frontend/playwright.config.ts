import { defineConfig } from '@playwright/test';

/** Port from config/test.yml. */
const ORIGIN = 'http://127.0.0.1:8022';

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  workers: 1, // The tests share one database, and the first expects it to be empty.
  expect: { timeout: 5_000 },
  use: { actionTimeout: 5_000, baseURL: `${ORIGIN}/candidatus/`, screenshot: 'only-on-failure' },
  webServer: { command: 'npm run build && ./e2e/server.zsh', url: `${ORIGIN}/health`, reuseExistingServer: false, timeout: 60_000 },
});
