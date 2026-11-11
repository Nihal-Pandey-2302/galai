// The workbench's APFC card (P12) on apfc.row() of the synthetic fleet units' year of bills
// (fixture made from data/fleet.json with galai.apfc and galai.views._flags).
// Every number expected here is read from the fixture, so a regenerated fixture needs no edit.
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import fixture from '../fixtures/auditor/apfc.json'
import { makeFmt } from '../shell/fmt'
import { I18nProvider, loadLang, translate, useI18n, type Lang } from '../shell/i18n'
import { ApfcCard } from '../views/auditor/Apfc'
import { signed, type Apfc } from '../views/auditor/lib'

function Card({ p }: { p: Apfc }) {
  const { t, fmt } = useI18n()
  return <ApfcCard p={p} synthetic adeetiePct={10} t={t} fmt={fmt} />
}
type Key = keyof typeof fixture
const data = (key: Key) => fixture[key].apfc as unknown as Apfc
async function show(key: Key, lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><Card p={data(key)} /></I18nProvider>)
}
const fmt = makeFmt('en')
const lakh = (v: number) => fmt.lakh(v, 2)
const yr = (v: number) => fmt.num(v, 1)
const tr = (key: string, vars?: Record<string, string | number>, lang: Lang = 'en') => translate(lang, `auditor.apfcCard.${key}`, vars)
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const has = (s: string, anchor = false) => expect(screen.getByText(new RegExp((anchor ? '^' : '') + esc(s)))).toBeTruthy()
const lead = (p: Apfc, lang: Lang = 'en') => tr('lead', { kvar: fmt.num(p.added_kvar), target: fmt.num(p.target_pf, 2), saving: lakh(p.saving_lakh_yr), capex: lakh(p.capex_lakh), payback: yr(p.payback_yr!) }, lang)

describe('APFC panel', () => {
  it('gives the panel, the saving, the cost and the payback, with their ranges', async () => {
    const p = data('kolhapur_medium')
    await show('kolhapur_medium')
    expect(screen.getByText(lead(p))).toBeTruthy()
    has(tr('ranges', {
      saving: fmt.span(lakh(p.saving_lakh_yr_range[0]), lakh(p.saving_lakh_yr_range[1])),
      capex: fmt.span(lakh(p.capex_lakh_range[0]), lakh(p.capex_lakh_range[1])),
      payback: fmt.span(yr(p.payback_yr_range![0]), yr(p.payback_yr_range![1])),
    }))
  })

  it('labels the current PF by where it comes from and the target as an assumption with its sweep', async () => {
    const p = data('kolhapur_medium')
    await show('kolhapur_medium')
    has(tr('pfNowVal', { pf: fmt.num(p.pf_mean, 3), n: fmt.num(p.months) }), true)
    has(p.pf_source_code === 'synthetic' ? tr('pfFrom.synthetic', { pf: fmt.num(p.pf_assumed!, 2) }) : tr('pfFrom.bills'))
    has(tr('pfSource', { src: p.pf_source }), true)   // the source text, in the sources
    expect(p.sources.target.startsWith('ASSUMPTION')).toBe(true)
    has(p.sources.target, true)
    expect(screen.getAllByRole('table').some((tb) => p.sweep.every((x) => tb.textContent!.includes(fmt.num(x.added_kvar))))).toBe(true)
  })

  it('says plainly it cuts billed kVAh, not energy, and sits outside the package', async () => {
    const p = data('kolhapur_medium')
    expect(p.billing_unit).toBe('kVAh')
    await show('kolhapur_medium')
    has(`${tr('cuts.kvah')} ${tr('notEnergy', { pct: fmt.num(10) })}`)
    expect(screen.queryByText(tr('pfClauseNow'))).toBeNull()
  })

  it('on a kWh tariff shows the power factor clause, a rebate as a negative amount', async () => {
    const p = data('rajkot_shared3')
    expect(p.billing_unit).toBe('kWh')
    await show('rajkot_shared3')
    has(tr('cuts.kwh'))
    expect(screen.getByText(tr('pfClauseNow'))).toBeTruthy()
    expect(screen.getByText(signed(p.current_pf_adjustment_rs, (v) => fmt.rs(v)))).toBeTruthy()
    expect(screen.getByText(fmt.rs(p.pf_adjustment_cut_rs))).toBeTruthy()
    if (p.current_pf_adjustment_rs < 0) expect(screen.getByText(/^−Rs /)).toBeTruthy()
  })

  it('in Marathi too', async () => {
    const p = data('agra_night')
    expect(lead(p, 'mr')).not.toBe(lead(p))   // a Marathi string, not the English fallback
    await show('agra_night', 'mr')
    expect(screen.getByText(lead(p, 'mr'))).toBeTruthy()
  })
})
