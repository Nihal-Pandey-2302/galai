import { lazy } from 'react'
import type { RouteDef } from '../../shell'

// Loaded when first opened (row P15: a smaller first download on a cheap phone).
const ClusterView = lazy(() => import('./Cluster').then((m) => ({ default: m.ClusterView })))

export const routes: RouteDef[] = [
  { path: '/cluster', view: ClusterView, roles: ['auditor', 'owner', 'public'], nav: { key: 'cluster.nav', place: 'top', order: 30 }, chrome: 'full' },
]
