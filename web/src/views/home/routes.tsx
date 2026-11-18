// The front door at '/'.
import { lazy } from 'react'
import type { RouteDef } from '../../shell/router'

const Home = lazy(() => import('./Home').then((m) => ({ default: m.Home })))

export const routes: RouteDef[] = [
  { path: '/', view: Home, roles: ['public'], chrome: 'full' },
]
