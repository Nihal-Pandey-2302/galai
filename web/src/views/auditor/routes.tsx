import type { RouteDef } from '../../shell'
import { DprView } from './Dpr'
import { WhatIfView } from './WhatIf'
import { WorkbenchView } from './Workbench'

export const routes: RouteDef[] = [
  { path: '/u/:unit/workbench', view: WorkbenchView, roles: ['auditor'], nav: { key: 'auditor.nav.workbench', place: 'unit', order: 30 }, chrome: 'full' },
  { path: '/u/:unit/whatif', view: WhatIfView, roles: ['auditor'], nav: { key: 'auditor.nav.whatif', place: 'unit', order: 40 }, chrome: 'full' },
  { path: '/u/:unit/dpr', view: DprView, roles: ['auditor'], nav: { key: 'auditor.nav.dpr', place: 'unit', order: 50 }, chrome: 'print' },
]
