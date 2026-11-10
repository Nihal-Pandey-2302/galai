import { describe, expect, it } from 'vitest'
import { fill, legacyRedirect, match, parseHash, ROUTES, type RouteDef } from '../shell/router'

const V = () => null
const routes: RouteDef[] = [
  { path: '/units', view: V, roles: ['auditor'] },
  { path: '/units/new', view: V, roles: ['auditor'] },
  { path: '/units/:id', view: V, roles: ['auditor'] },
  { path: '/u/:unit/today', view: V, roles: ['auditor'] },
]

describe('router', () => {
  it('literal segments beat parameters', () => {
    expect(match('/units/new', routes)?.route.path).toBe('/units/new')
    expect(match('/units/7', routes)?.params).toEqual({ id: '7' })
    expect(match('/u/kolhapur_medium/today', routes)?.params).toEqual({ unit: 'kolhapur_medium' })
    expect(match('/nope', routes)).toBeNull()
  })
  it('parses the hash and its query', () => {
    const { path, query } = parseHash('#/u/3/today?lang=mr')
    expect(path).toBe('/u/3/today')
    expect(query.get('lang')).toBe('mr')
  })
  it('fills paths and redirects the first dashboard\'s links', () => {
    expect(fill('/u/:unit/today', { unit: 'a b' })).toBe('/u/a%20b/today')
    expect(legacyRedirect('#owner?tnerc')).toBe('/demo/owner?tariff=tnerc')
    expect(legacyRedirect('#/units')).toBeNull()
  })
  it('finds every area\'s routes.tsx', () => {
    const paths = ROUTES.map((r) => r.path)
    expect(paths).toContain('/units/new')
    expect(paths).toContain('/demo/plan')
  })
})
