import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: './tests/browser', timeout: 30000, workers: 1,
  webServer: process.env.TEST_BASE_URL ? undefined : { command: 'npm start', url: 'http://127.0.0.1:4173/api/graph', reuseExistingServer: true, timeout: 60000 },
  use: { baseURL: process.env.TEST_BASE_URL || 'http://127.0.0.1:4173', browserName: 'chromium', launchOptions: { executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', args: ['--no-sandbox'] }, viewport: { width: 1440, height: 960 }, screenshot: 'only-on-failure', trace: 'retain-on-failure' },
  reporter: 'list', outputDir: 'artifacts/test-results',
});
