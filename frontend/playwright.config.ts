import { defineConfig } from '@playwright/test'

const preview = process.env.UPTIMEGUARD_PREVIEW || 'http://localhost:8000'
export default defineConfig({
  testDir: './e2e',
  timeout: 90000,
  workers: 1,
  use: {
    baseURL: preview,
    channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome',
    viewport: { width: 1440, height: 1000 },
    trace: 'retain-on-failure',
  },
})
