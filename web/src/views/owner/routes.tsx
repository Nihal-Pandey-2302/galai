import type { RouteDef } from '../../shell'
import { OwnerCardView } from './OwnerCard'

export const routes: RouteDef[] = [
  { path: '/u/:unit/card', view: OwnerCardView, roles: ['owner', 'auditor'], nav: { key: 'owner.nav', place: 'unit', order: 20 }, chrome: 'full' },
]
