// Supervisor routes (row 8). The row 7 shell finds every views/*/routes.tsx
// with import.meta.glob; nothing is registered elsewhere. The supervisor has no
// login: the share link (/s/:token) is the way in. Owners and auditors open the
// same screens under /u/:unit.
import { lazy } from 'react'
import type { RouteDef, Role } from '../../shell'

// Loaded when first opened (row P15): the share link pulls only the plan screen first.
const plan = () => import('./PlanScreen')
const Today = lazy(() => plan().then((m) => ({ default: m.TodayScreen })))
const Tomorrow = lazy(() => plan().then((m) => ({ default: m.TomorrowScreen })))
const PrintToday = lazy(() => plan().then((m) => ({ default: m.PrintTodayScreen })))
const PrintTomorrow = lazy(() => plan().then((m) => ({ default: m.PrintTomorrowScreen })))
const ChangedScreen = lazy(() => import('./ChangedScreen').then((m) => ({ default: m.ChangedScreen })))
const TapsScreen = lazy(() => import('./TapsScreen').then((m) => ({ default: m.TapsScreen })))
const LiveScreen = lazy(() => import('./LiveScreen').then((m) => ({ default: m.LiveScreen })))

const UNIT: Role[] = ['owner', 'auditor', 'supervisor']
const SHARE: Role[] = ['public']

export const routes: RouteDef[] = [
  { path: '/u/:unit/today', view: Today, roles: UNIT, nav: { key: 'supervisor.nav.today', place: 'unit', order: 20 } },
  { path: '/u/:unit/tomorrow', view: Tomorrow, roles: UNIT, nav: { key: 'supervisor.nav.tomorrow', place: 'unit', order: 21 } },
  { path: '/u/:unit/changed', view: ChangedScreen, roles: UNIT },
  { path: '/u/:unit/taps', view: TapsScreen, roles: UNIT },
  { path: '/u/:unit/live', view: LiveScreen, roles: UNIT, nav: { key: 'supervisor.nav.live', place: 'unit', order: 24 } },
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
