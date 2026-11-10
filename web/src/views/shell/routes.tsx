// Row 7's screens: sign-in, the portfolio, onboarding, a unit's page and its bills.
import { useEffect } from 'react'
import type { RouteDef, ViewProps } from '../../shell/router'
import { useSession } from '../../shell/session'
import { BillPage } from './bills/BillPage'
import { Login } from './Login'
import { Wizard } from './onboarding/Wizard'
import { Portfolio } from './Portfolio'
import { UnitHome } from './unit/UnitHome'

/** '/' sends each role to its start: sign-in, or the unit list. */
function Home({ navigate }: ViewProps) {
  const { session } = useSession()
  useEffect(() => { navigate(session ? '/units' : '/login') }, [session, navigate])
  return null
}

export const routes: RouteDef[] = [
  { path: '/', view: Home, roles: ['public'] },
  { path: '/login', view: Login, roles: ['public'] },
  { path: '/units', view: Portfolio, roles: ['auditor', 'owner'], nav: { key: 'app.nav.units', place: 'top', order: 10 } },
  { path: '/units/new', view: Wizard, roles: ['auditor', 'owner'], nav: { key: 'app.nav.onboard', place: 'top', order: 20 } },
  { path: '/u/:unit', view: UnitHome, roles: ['auditor', 'owner'], nav: { key: 'app.nav.unit', place: 'unit', order: 10 } },
  { path: '/u/:unit/bills/new', view: BillPage, roles: ['auditor', 'owner'], nav: { key: 'app.nav.bill', place: 'unit', order: 90 } },
]
