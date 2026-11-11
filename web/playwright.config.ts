// End-to-end run of the demo story (docs/PRODUCT.md 12, row 10b): the built web
// app against a running galai-api on a fresh demo database, in English and
// Hindi, at 360 and 1280 px. Chrome comes from the system (no download):
// E2E_CHANNEL=chromium uses Playwright's own build instead.
//   cd web && npm run e2e
import { defineConfig } from '@playwright/test'
import { E2E } from './e2e/env'
import type { Lang } from './e2e/i18n'

export default defineConfig<{ lang: Lang }>({
  testDir: './e2e',
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,                       // one API, one rig port: the projects run one after another
  retries: 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'e2e/.report' }]],
  outputDir: 'e2e/.results',
  use: {
    baseURL: E2E.web,
    channel: process.env.E2E_CHANNEL ?? 'chrome',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'en-360', use: { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, lang: 'en' } },
    { name: 'en-1280', use: { viewport: { width: 1280, height: 900 }, lang: 'en' } },
    { name: 'hi-360', use: { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, lang: 'hi' } },
    { name: 'hi-1280', use: { viewport: { width: 1280, height: 900 }, lang: 'hi' } },
  ],
  webServer: [
    {
      // a fresh demo database every run; the API reaches the rig the live step starts; the four projects
      // come from one address, so the per-address solver limit (30 a minute) is raised for the test
      command: `mkdir -p ${E2E.tmp} && rm -f ${E2E.tmp}/api.db && cd ../sim && DATABASE_URL=sqlite:///${E2E.tmp}/api.db `
        + `PORT=${E2E.apiPort} RIG_URL=${E2E.rig} GALAI_RATE_PER_MIN=600 uv run galai-api --reset-demo`,
      url: `${E2E.api}/health`, timeout: 120_000, reuseExistingServer: false,
    },
    {
      command: `VITE_API_URL=${E2E.api} npx vite build --outDir e2e/.dist --emptyOutDir && npx vite preview --outDir e2e/.dist --port ${E2E.webPort} --strictPort`,
      url: E2E.web, timeout: 120_000, reuseExistingServer: false,
    },
  ],
})
