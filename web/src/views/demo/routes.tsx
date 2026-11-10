// The first dashboard (archetype model, data/results.json), kept as it was
// until rows 8 and 9 replace it: '#/demo/plan?tariff=tnerc'.
// Loaded on demand: they read results.json, which the shell's screens do not need up front.
import { lazy, type ComponentType } from 'react'
import type { RouteDef, ViewProps } from '../../shell/router'

type TariffKey = 'msedcl' | 'tnerc'
const tariff = (q: URLSearchParams): TariffKey => (q.get('tariff') === 'tnerc' ? 'tnerc' : 'msedcl')
const wrap = (load: () => Promise<ComponentType<{ tariff: TariffKey }>>) => {
  const V = lazy(() => load().then((C) => ({ default: C })))
  return ({ query }: ViewProps) => <V tariff={tariff(query)} />
}

const all = ['owner', 'auditor', 'public'] as const
export const routes: RouteDef[] = [
  { path: '/demo/plan', view: wrap(() => import('./Plan').then((m) => m.Plan)), roles: [...all] },
  { path: '/demo/owner', view: wrap(() => import('./Owner').then((m) => m.Owner)), roles: [...all] },
  { path: '/demo/auditor', view: wrap(() => import('./Auditor').then((m) => m.Auditor)), roles: [...all] },
  { path: '/demo/whatif', view: wrap(() => import('./WhatIf').then((m) => m.WhatIf)), roles: [...all] },
]
