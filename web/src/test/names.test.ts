// Data names shown through the locales (shell/names.ts): the fleet units' display names stay
// tied to data/fleet.json, and every lookup falls back to the data's own text.
import { describe, expect, it } from 'vitest'
import fleet from '../data/fleet.json'
import { DICTS, translate, type T } from '../shell/i18n'
import { gradeName, shortName, unitName, zoneName } from '../shell/names'

const tOf = (l: 'en' | 'hi' | 'mr'): T => (k, v) => translate(l, k, v)
const figures = (s: string) => (s.match(/\d+/g) ?? []).sort().join(',')
const units = Object.entries((fleet as { units: Record<string, { name: string }> }).units)

describe('unit names', () => {
  it('every fleet unit has a name in each language, the English one the data name without "(synthetic)"', () => {
    expect(units.length).toBe(5)
    for (const [k, u] of units) {
      expect(DICTS.en[`common.unitName.${k}`]).toBe(u.name.replace(/ \(synthetic\)$/, ''))
      for (const l of ['hi', 'mr'] as const) {
        const s = DICTS[l][`common.unitName.${k}`]
        expect(s, `${l} ${k}`).toBeTruthy()
        expect(figures(s), `${l} ${k} carries the data's figures`).toBe(figures(u.name))
      }
    }
  })

  it('falls back to the data name for a unit the locales do not know, and drops "(synthetic)"', () => {
    const t = tOf('hi')
    expect(unitName(t, 'kolhapur_medium', 'whatever')).toBe(DICTS.hi['common.unitName.kolhapur_medium'])
    expect(unitName(t, null, 'Shree Castings, Kolhapur')).toBe('Shree Castings, Kolhapur')
    expect(unitName(t, 'not_a_fleet_unit', 'A unit (synthetic)')).toBe('A unit')
    expect(shortName('Kolhapur medium unit, 2 x 1 t on a shared supply')).toBe('Kolhapur medium unit')
  })
})

describe('grades and zones', () => {
  it('translates the grades the app knows and keeps any other as the profile names it', () => {
    expect(gradeName(tOf('mr'), 'Grey iron')).toBe(DICTS.mr['common.grade.grey_iron'])
    expect(gradeName(tOf('hi'), 'SG iron')).toBe(DICTS.hi['common.grade.sg_iron'])
    expect(gradeName(tOf('hi'), 'Steel 1020')).toBe('Steel 1020')
  })

  it('keeps zone letters as printed and names the other tariffs\' zones', () => {
    const t = tOf('hi')
    expect(zoneName(t, 'C')).toBe('C')
    expect(zoneName(t, 'offpeak')).toBe(DICTS.hi['common.zone.offpeak'])
    expect(zoneName(t, 'some_new_zone')).toBe('some_new_zone')
  })
})
