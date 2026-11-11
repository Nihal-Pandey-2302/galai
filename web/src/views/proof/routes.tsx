// The proof pages (s18): the public bills to the paisa and the savings verification report.
import { lazy } from 'react'
import type { RouteDef } from '../../shell/router'

const BillCheckView = lazy(() => import('./BillCheck').then((m) => ({ default: m.BillCheckView })))
const MvView = lazy(() => import('./Mv').then((m) => ({ default: m.MvView })))

export const routes: RouteDef[] = [
  { path: '/demo/bill', view: BillCheckView, roles: ['owner', 'auditor', 'public'], chrome: 'full' },
  { path: '/u/:unit/mv', view: MvView, roles: ['owner', 'auditor'], nav: { key: 'app.nav.mv', place: 'unit', order: 45 }, chrome: 'full' },
]
