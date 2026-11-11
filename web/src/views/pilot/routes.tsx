import { lazy } from 'react'
import type { RouteDef } from '../../shell'

// Loaded when first opened (row P15: a smaller first download on a cheap phone).
const PilotView = lazy(() => import('./Pilot').then((m) => ({ default: m.PilotView })))

export const routes: RouteDef[] = [
  { path: '/pilot', view: PilotView, roles: ['auditor', 'owner', 'public'], nav: { key: 'pilot.nav', place: 'top', order: 35 }, chrome: 'full' },
]
