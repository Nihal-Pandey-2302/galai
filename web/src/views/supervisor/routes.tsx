// Supervisor routes (row 8). The row 7 shell finds every views/*/routes.tsx
// with import.meta.glob; nothing is registered elsewhere. The supervisor has no
// login: the share link (/s/:token) is the way in. Owners and auditors open the
// same screens under /u/:unit.
import type { ComponentType } from 'react'
import { ChangedScreen } from './ChangedScreen'
import { LiveScreen } from './LiveScreen'
import { PrintTodayScreen as PrintToday, PrintTomorrowScreen as PrintTomorrow, TodayScreen as Today, TomorrowScreen as Tomorrow } from './PlanScreen'
import { TapsScreen } from './TapsScreen'
import type { ViewProps } from './types'

type Role = 'owner' | 'auditor' | 'supervisor' | 'public'
export type RouteDef = {
  path: string
  view: ComponentType<ViewProps>
  roles: Role[]
  nav?: { key: string; place: 'unit' | 'top'; order?: number }
  chrome?: 'full' | 'bare' | 'print'
}

const UNIT: Role[] = ['owner', 'auditor', 'supervisor']
const SHARE: Role[] = ['public']

export const routes: RouteDef[] = [
  { path: '/u/:unit/today', view: Today, roles: UNIT, nav: { key: 'supervisor.nav.today', place: 'unit', order: 10 } },
  { path: '/u/:unit/tomorrow', view: Tomorrow, roles: UNIT, nav: { key: 'supervisor.nav.tomorrow', place: 'unit', order: 11 } },
  { path: '/u/:unit/changed', view: ChangedScreen, roles: UNIT },
  { path: '/u/:unit/taps', view: TapsScreen, roles: UNIT },
  { path: '/u/:unit/live', view: LiveScreen, roles: UNIT, nav: { key: 'supervisor.nav.live', place: 'unit', order: 14 } },
  { path: '/u/:unit/today/print', view: PrintToday, roles: UNIT, chrome: 'print' },
  { path: '/u/:unit/tomorrow/print', view: PrintTomorrow, roles: UNIT, chrome: 'print' },

  { path: '/s/:token', view: Today, roles: SHARE, chrome: 'bare' },
  { path: '/s/:token/tomorrow', view: Tomorrow, roles: SHARE, chrome: 'bare' },
  { path: '/s/:token/changed', view: ChangedScreen, roles: SHARE, chrome: 'bare' },
  { path: '/s/:token/taps', view: TapsScreen, roles: SHARE, chrome: 'bare' },
  { path: '/s/:token/live', view: LiveScreen, roles: SHARE, chrome: 'bare' },
  { path: '/s/:token/print', view: PrintToday, roles: SHARE, chrome: 'print' },
  { path: '/s/:token/tomorrow/print', view: PrintTomorrow, roles: SHARE, chrome: 'print' },
]
