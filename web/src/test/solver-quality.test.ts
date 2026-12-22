// The words a plan's solver block gets, on the solver pill and the live badge: proven, a gap, unproven, or
// which plan the planner kept (planning.KEPT) when the solver's plan was no cheaper on the evaluator.
import { beforeAll, describe, expect, it } from 'vitest'
import { DICTS, loadLang, translate } from '../shell/i18n'
import { quality, qualityText, type SolverState } from '../views/supervisor/quality'

const pct = (v: number, d = 1) => `${v.toFixed(d)}%`
const en = (key: string, vars?: Record<string, string | number>) => translate('en', key, vars)

describe('solver quality label', () => {
  beforeAll(async () => { await loadLang('hi'); await loadLang('mr') })

  it.each<[SolverState, string]>([
    [{ proven_optimal: true, mip_gap: 0, status: 'Optimal' }, 'Best plan (proven)'],
    [{ proven_optimal: false, mip_gap: 0.0051, status: 'Optimal' }, 'Good plan, within 0.5% of the best'],
    [{ proven_optimal: false, mip_gap: null, status: 'Optimal' }, 'Quick plan, not yet checked against the best'],
    [{ proven_optimal: false, mip_gap: null }, 'Quick plan, not yet checked against the best'],
    [{ proven_optimal: false, mip_gap: null, status: 'kept_rule_plan' }, 'Rule plan kept: the solver found none cheaper'],
    [{ proven_optimal: false, mip_gap: null, status: 'kept_rule_plan_more_heats' }, 'Rule plan kept: it melts more heats'],
    [{ proven_optimal: false, mip_gap: null, status: 'kept_current_plan' }, 'Current plan kept: the solver found none cheaper'],
    [{ proven_optimal: false, mip_gap: null, status: 'kept_usual_day' }, 'Usual day kept: the solver found none cheaper'],
  ])('%j -> %s', (s, label) => {
    expect(qualityText(s, en, pct)).toBe(label)
    expect(quality(s).ok).toBe(s.proven_optimal && !String(s.status ?? '').startsWith('kept_'))
  })

  it('a kept plan never says best or proven, in any language, and fits one phone line or two', () => {
    for (const lang of ['en', 'hi', 'mr'] as const) {
      for (const k of ['rules', 'rulesMoreHeats', 'current', 'usual']) {
        const s = DICTS[lang][`supervisor.solver.kept.${k}`]
        expect(s, `${lang} supervisor.solver.kept.${k}`).toBeTruthy()
        expect(s).not.toMatch(/best|proven|सबसे अच्छ|साबित|सर्वोत्तम|सिद्ध/i)
        expect(s.length).toBeLessThanOrEqual(70)
      }
    }
  })
})
