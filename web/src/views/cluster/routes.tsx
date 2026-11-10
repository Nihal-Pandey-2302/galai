import type { RouteDef } from '../../shell'
import { ClusterView } from './Cluster'

export const routes: RouteDef[] = [
  { path: '/cluster', view: ClusterView, roles: ['auditor', 'owner', 'public'], nav: { key: 'cluster.nav', place: 'top', order: 30 }, chrome: 'full' },
]
