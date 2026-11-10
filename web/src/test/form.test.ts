// The wizard's answers become exactly the dict galai.fleet.onboard(form) takes.
import { describe, expect, it } from 'vitest'
import { errors, initialState, provenanceOf, toForm, UNKNOWN, type WizardState } from '../views/shell/onboarding/form'

function filled(): WizardState {
  const s = initialState()
  s.unit.name = 'Shree Castings'
  s.furnaces.capacity_t = 1
  s.output.good_t_month = 240
  return s
}

describe('toForm', () => {
  it('sends only what the owner answered', () => {
    expect(toForm(filled())).toEqual({
      unit: { name: 'Shree Castings', cluster: 'Kolhapur', tariff_id: 'msedcl/ht-ia/2026-04-01' },
      furnaces: { count: 2, capacity_t: 1, has_lid: false },
      output: { good_t_month: 240 },
      shop_floor: { shifts: [['07:00', '23:00']] },
    })
  })

  it('maps every answer to onboard()\'s field', () => {
    const s = filled()
    Object.assign(s.furnaces, { rated_kw: 700, type: 'igbt', has_lid: true })
    s.supply = { together: 'no', kw: '' }
    s.shop.sg_share_pct = 30
    s.shop.mould_buffer_h = UNKNOWN
    s.output.operating_days = 300
    s.bill.pf = 0.95
    s.bill.cd = 1650
    s.priors.off_shift_kw = 10
    expect(toForm(s)).toEqual({
      unit: { name: 'Shree Castings', cluster: 'Kolhapur', tariff_id: 'msedcl/ht-ia/2026-04-01' },
      furnaces: { count: 2, capacity_t: 1, rated_kw: 700, type: 'igbt', has_lid: true },
      supplies: [{ id: 'S1', kind: 'changeover' }],
      output: { good_t_month: 240, operating_days: 300 },
      shop_floor: {
        shifts: [['07:00', '23:00']],
        grades: [{ name: 'Grey iron', share: 0.7 }, { name: 'SG iron', share: 0.3 }],
        mould_buffer_h: 'unknown',
      },
      bill: { pf: 0.95, contract_demand_kva: 1650 },
      priors: { off_shift_kw: 10 },
    })
  })

  it('"I don\'t know" on rated power leaves it out (onboard reads it directly)', () => {
    const s = filled()
    s.furnaces.rated_kw = UNKNOWN
    s.shop.shifts_unknown = true
    const f = toForm(s)
    expect(f.furnaces).not.toHaveProperty('rated_kw')
    expect(f.shop_floor?.shifts).toBe('unknown')
  })

  it('a shared supply carries its cap; one furnace is its own changeover', () => {
    const s = filled()
    s.supply = { together: 'yes', kw: 1250 }
    expect(toForm(s).supplies).toEqual([{ id: 'S1', kind: 'shared', kw: 1250 }])
    s.furnaces.count = 1
    expect(toForm(s).supplies).toEqual([{ id: 'S1', kind: 'changeover' }])
  })
})

describe('errors and provenance', () => {
  it('blocks each step until its answers are there', () => {
    const s = initialState()
    expect(errors(s, 0)).toEqual(['unit.name'])
    expect(errors(s, 2)).toEqual(['furnaces.capacity_t'])
    expect(errors(s, 4)).toEqual(['output.good_t_month'])
    expect(errors(filled(), 0)).toEqual([])
  })
  it('marks defaults the way the server does', () => {
    const p = provenanceOf(toForm(filled()))
    expect(p['output.good_t_month']).toBe('owner')
    expect(p['shop_floor.shifts']).toBe('owner')
    expect(p['furnaces.rated_kw']).toMatch(/^default/)
    expect(p['bill.contract_demand_kva']).toMatch(/^derived/)
  })
})
