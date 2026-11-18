// The design kit's preview (#/kit): a dev-only page with placeholder values, every piece in light
// and dark. Only `npm run dev` registers it; in a production build the condition is false at build
// time, so the import below is dropped and the bundle carries no kit route (test/kit.test.ts checks).
import { lazy } from 'react'
import type { RouteDef } from '../../shell/router'

export const routes: RouteDef[] = import.meta.env.DEV
  ? [{ path: '/kit', view: lazy(() => import('./Kit').then((m) => ({ default: m.Kit }))), roles: ['public'], chrome: 'full' }]
  : []
