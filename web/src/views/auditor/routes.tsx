import { lazy } from 'react'
import type { RouteDef } from '../../shell'

// Loaded when first opened (row P15: a smaller first download on a cheap phone).
const DprView = lazy(() => import('./Dpr').then((m) => ({ default: m.DprView })))
const WhatIfView = lazy(() => import('./WhatIf').then((m) => ({ default: m.WhatIfView })))
const WorkbenchView = lazy(() => import('./Workbench').then((m) => ({ default: m.WorkbenchView })))

export const routes: RouteDef[] = [
  { path: '/u/:unit/workbench', view: WorkbenchView, roles: ['auditor'], nav: { key: 'auditor.nav.workbench', place: 'unit', order: 30 }, chrome: 'full' },
  { path: '/u/:unit/whatif', view: WhatIfView, roles: ['auditor'], nav: { key: 'auditor.nav.whatif', place: 'unit', order: 40 }, chrome: 'full' },
  { path: '/u/:unit/dpr', view: DprView, roles: ['auditor'], nav: { key: 'auditor.nav.dpr', place: 'unit', order: 50 }, chrome: 'print' },
]
