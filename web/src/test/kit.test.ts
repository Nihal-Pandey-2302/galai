// The design kit's preview (#/kit) is a dev-only page with placeholder values: a production build
// registers no kit route. (The static e2e also opens #/kit on the published build and finds nothing.)
import { afterEach, describe, expect, it, vi } from 'vitest'

describe('kit preview', () => {
  afterEach(() => { vi.unstubAllEnvs(); vi.resetModules() })

  it('is registered in development only', async () => {
    vi.stubEnv('DEV', true)
    expect((await import('../views/kit/routes')).routes.map((r) => r.path)).toEqual(['/kit'])
    vi.resetModules()
    vi.stubEnv('DEV', false)
    expect((await import('../views/kit/routes')).routes).toEqual([])
  })
})
