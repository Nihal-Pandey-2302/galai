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
    // the live system: galai-api + the web app built against it
    ...(['en', 'hi'] as const).flatMap((lang) => [
      { name: `${lang}-360`, testMatch: 'demo.spec.ts', use: { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, lang } },
      { name: `${lang}-1280`, testMatch: 'demo.spec.ts', use: { viewport: { width: 1280, height: 900 }, lang } },
    ]),
    // the static demo (GitHub Pages): the build with no API, served under /galai/
    ...(['en', 'hi'] as const).flatMap((lang) => [
      { name: `static-${lang}-360`, testMatch: 'static.spec.ts', use: { baseURL: E2E.staticWeb, viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, lang } },
      { name: `static-${lang}-1280`, testMatch: 'static.spec.ts', use: { baseURL: E2E.staticWeb, viewport: { width: 1280, height: 900 }, lang } },
    ]),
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
    {
      // as GitHub Pages serves it: the plain build (demo mode) under the repository's path, its live solver
      // pointed at an address the tests answer (E2E.liveSolver), never the hosted one
      command: `VITE_LIVE_URL=${E2E.liveSolver} npx vite build --outDir e2e/.dist-static --emptyOutDir && npx vite preview --outDir e2e/.dist-static --port ${E2E.staticPort} --strictPort --base /galai/`,
      url: E2E.staticWeb, timeout: 120_000, reuseExistingServer: false,
    },
  ],
})
