import { lazy } from 'react'
import type { RouteDef } from '../../shell'

// Loaded when first opened (row P15: a smaller first download on a cheap phone).
const OwnerCardView = lazy(() => import('./OwnerCard').then((m) => ({ default: m.OwnerCardView })))

export const routes: RouteDef[] = [
  { path: '/u/:unit/card', view: OwnerCardView, roles: ['owner', 'auditor'], nav: { key: 'owner.nav', place: 'unit', order: 20 }, chrome: 'full' },
]
