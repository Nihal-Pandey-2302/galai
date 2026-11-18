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
    expect(legacyRedirect('#owner?tnerc')).toBe('/u/kolhapur_medium/card?as=owner')
    expect(legacyRedirect('#/demo/plan')).toBe('/s/demo-kolhapur_medium')
    expect(legacyRedirect('#/demo/whatif?tariff=tnerc')).toBe('/u/kolhapur_medium/whatif?as=auditor')
    expect(legacyRedirect('#auditor')).toBe('/u/kolhapur_medium/workbench?as=auditor')
    expect(legacyRedirect('#/demo/bill')).toBeNull()
    expect(legacyRedirect('#/units')).toBeNull()
  })
  it('finds every area\'s routes.tsx', () => {
    const paths = ROUTES.map((r) => r.path)
    expect(paths).toContain('/units/new')
    expect(paths).toContain('/demo/bill')
    expect(paths).not.toContain('/demo/plan')            // the first dashboard: redirected, see legacyRedirect
  })
})

describe('ranges by language', () => {
  it('joins the ends the locale\'s way', async () => {
    const { makeFmt } = await import('../shell/fmt')
    const { translate } = await import('../shell/i18n')
    const f = (l: 'en' | 'hi' | 'mr') => makeFmt(l, translate(l, 'common.range'))
    expect(f('en').range(6, 29.8, (v) => f('en').crore(v))).toBe('Rs 6.0 cr to Rs 29.8 cr')
    expect(f('hi').span('07:00', '23:00')).toBe('07:00 से 23:00')
    expect(f('mr').span('07:00', '23:00')).toBe('07:00 ते 23:00')
    expect(f('mr').num(123456)).toBe('1,23,456')     // Latin digits, Indian grouping
  })
})
