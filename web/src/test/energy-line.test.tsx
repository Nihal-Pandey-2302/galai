// Tomorrow's energy line: the plan's kWh per tonne against the usual day's, both from the evaluator
// (numbers.kwh_t, vs_usual.usual_kwh_t). Same within 0.05%, lower below it, nothing above it.
// The plan is the recorded live plan for Kolhapur medium (src/fixtures/live/), its kWh per tonne moved.
import { cleanup, render, screen } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { energyVsUsual } from '../views/supervisor/energy'
import { DayTiles } from '../views/supervisor/parts'
import type { DayPlan, Plan } from '../views/supervisor/types'

const rec = JSON.parse(readFileSync(join(__dirname, '../fixtures/live/kolhapur_medium.plan.json'), 'utf8'))
const usual = rec.plan.vs_usual.usual_kwh_t as number
const at = (kwh_t: number): Plan => ({ ...rec.plan, numbers: { ...rec.plan.numbers, kwh_t } })
const day = (p: Plan) => ({ ...rec, day: 'tomorrow', plan: p }) as DayPlan

async function show(p: Plan, lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><DayTiles day={day(p)} /></I18nProvider>)
}
afterEach(cleanup)

describe('energy per tonne against the usual day', () => {
  it('the recorded guarded plan uses what the usual day uses: "same"', async () => {
    expect(rec.plan.numbers.kwh_t).toBe(usual)
    expect(energyVsUsual(rec.plan)).toBe('same')
    await show(at(usual * (1 + 0.0004)))                      // inside 0.05%: still the same
    expect(screen.getByText(/Energy per tonne: same as the usual day/)).toBeTruthy()
    expect(screen.queryByText(/lower than the usual day/)).toBeNull()
  })

  it('a plan below the usual day: "lower"', async () => {
    expect(energyVsUsual(at(usual * 0.99))).toBe('lower')
    await show(at(usual * 0.99))
    expect(screen.getByText(/Energy per tonne: lower than the usual day/)).toBeTruthy()
    await cleanup()
    await show(at(usual * 0.99), 'hi')
    expect(screen.getByText(/प्रति टन ऊर्जा: सामान्य दिन से कम/)).toBeTruthy()
  })

  it('a plan above the usual day, or one without the usual day\'s figure: nothing', async () => {
    expect(energyVsUsual(at(usual * 1.006))).toBeNull()
    await show(at(usual * 1.006))
    expect(screen.queryByText(/Energy per tonne:/)).toBeNull()
    const bare = { ...rec.plan, vs_usual: { ...rec.plan.vs_usual, usual_kwh_t: undefined } }
    expect(energyVsUsual(bare)).toBeNull()
    expect(energyVsUsual({ ...rec.plan, vs_usual: undefined })).toBeNull()
  })
})
