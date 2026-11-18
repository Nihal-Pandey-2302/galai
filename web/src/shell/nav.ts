// The menus, in one place: the main menu (every screen) and a unit's tabs in four groups, by who
// each screen is for. Screens keep their own routes (views/*/routes.tsx); a menu entry names a
// path, and the shell shows it only where that route exists and the viewer may open it.
import { DOCS } from './demo'
import type { Role, RouteDef } from './router'

/** May this viewer open this route? */
export function allowed(r: RouteDef, role: Role) {
  return r.roles.includes('public') || r.roles.includes(role)
}

export interface TopItem { key: string; path?: string; href?: string }
export const TOP_MENU: TopItem[] = [
  { key: 'app.nav.home', path: '/' },
  { key: 'app.nav.units', path: '/units' },
  { key: 'cluster.nav', path: '/cluster' },
  { key: 'pilot.nav', path: '/pilot' },
  { key: 'app.nav.billCheck', path: '/demo/bill' },
  { key: 'app.nav.how', href: `${DOCS}/METHODOLOGY.md` },
]

export type GroupKey = 'floor' | 'owner' | 'auditor' | 'setup'
export interface UnitGroup { key: GroupKey; tabs: { key: string; path: string }[] }
export const UNIT_GROUPS: UnitGroup[] = [
  { key: 'floor', tabs: [
    { key: 'supervisor.nav.today', path: '/u/:unit/today' },
    { key: 'supervisor.nav.tomorrow', path: '/u/:unit/tomorrow' },
    { key: 'supervisor.nav.live', path: '/u/:unit/live' },
    { key: 'supervisor.nav.changed', path: '/u/:unit/changed' },
    { key: 'supervisor.nav.taps', path: '/u/:unit/taps' },
  ] },
  { key: 'owner', tabs: [
    { key: 'owner.nav', path: '/u/:unit/card' },
    { key: 'app.nav.mv', path: '/u/:unit/mv' },
  ] },
  { key: 'auditor', tabs: [
    { key: 'auditor.nav.workbench', path: '/u/:unit/workbench' },
    { key: 'auditor.nav.whatif', path: '/u/:unit/whatif' },
    { key: 'auditor.nav.dpr', path: '/u/:unit/dpr' },
  ] },
  { key: 'setup', tabs: [
    { key: 'app.nav.unit', path: '/u/:unit' },
    { key: 'app.nav.bill', path: '/u/:unit/bills/new' },
  ] },
]
