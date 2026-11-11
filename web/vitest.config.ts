// Tests run in jsdom (npm test). Kept apart from vite.config.ts: vitest ships
// its own vite, whose types differ from the app's.
import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    exclude: ['e2e/**', 'node_modules/**'],
  },
})
