// The workbench's contract demand card (P11) on contract.recommend() of four synthetic fleet units'
// year of bills (fixture: their audit.contract_demand and contract-demand flags from data/views.json).
// Every number expected here is read from the fixture, so a regenerated fixture needs no edit.
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import fixture from '../fixtures/auditor/contract-demand.json'
import { makeFmt } from '../shell/fmt'
import { I18nProvider, loadLang, translate, useI18n, type Lang } from '../shell/i18n'
import { ContractDemandCard } from '../views/auditor/ContractDemand'
import type { ContractDemand } from '../views/auditor/lib'

// jsdom has no ResizeObserver; the cost curve only needs one to exist
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never

function Card({ cd }: { cd: ContractDemand }) {
  const { t, fmt } = useI18n()
  return <ContractDemandCard cd={cd} synthetic t={t} fmt={fmt} />
}
type Key = keyof typeof fixture
const data = (key: Key) => fixture[key].contract_demand as unknown as ContractDemand
async function show(key: Key, lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><Card cd={data(key)} /></I18nProvider>)
}
const fmt = makeFmt('en')
const tr = (key: string, vars?: Record<string, string | number>, lang: Lang = 'en') => translate(lang, `auditor.cdCard.${key}`, vars)
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const has = (s: string) => expect(screen.getByText(new RegExp(esc(s)))).toBeTruthy()
const vars = (params: Record<string, number | number[]> | undefined) => Object.fromEntries(Object.entries(params ?? {}).flatMap(([k, v]) =>
  Array.isArray(v) ? v.map((x, i) => [`${k}_${i}`, fmt.num(x, Number.isInteger(x) ? 0 : 2)]) : [[k, fmt.num(v, Number.isInteger(v) ? 0 : 2)]]))
const lockVars = (l: NonNullable<ContractDemand['change']['reduce_lock_in']>) => ({
  m: fmt.num(l.months), bm: l.buyout_months_max != null ? fmt.num(l.buyout_months_max) : '-',
  fp: fmt.num(l.free_pct), fa: l.free_after_months != null ? fmt.num(l.free_after_months) : '-',
})

describe('contract demand', () => {
  it('says what to ask for and what the year costs either way, from the bill engine', async () => {
    const cd = data('kolhapur_medium')
    await show('kolhapur_medium')
    expect(screen.getByText(tr(`lead.${cd.direction}`, { cur: fmt.num(cd.current_kva), rec: fmt.num(cd.recommended_kva) }))).toBeTruthy()
    expect(Math.round(cd.saving_rs_year)).not.toBe(0)
    has(cd.saving_rs_year > 0 ? tr('saves', { v: fmt.rs(cd.saving_rs_year) }) : tr('costsMore', { v: fmt.rs(-cd.saving_rs_year) }))
    if (cd.recommended.months_over === 0) has(tr('recNoOver', { rec: fmt.num(cd.recommended_kva) }))
    has(cd.current.months_over
      ? tr('over', { cur: fmt.num(cd.current_kva), n: fmt.num(cd.current.months_over), months: fmt.num(cd.months), excess: fmt.rs(cd.current.excess_rs_year) })
      : tr('noOver', { cur: fmt.num(cd.current_kva) }))
    has(tr('withMargin', { h: fmt.num(cd.headroom_pct, 1), n: fmt.num(cd.current.months_over_with_margin), months: fmt.num(cd.months) }))
  })

  it('says a raise that never changes a bill costs nothing, not "saves Rs 0"', async () => {
    const cd = data('belagavi_changeover')
    expect(cd.direction).toBe('raise')
    expect(Math.round(cd.saving_rs_year)).toBe(0)
    await show('belagavi_changeover')
    has(tr('costsNothing'))
    expect(screen.queryByText(new RegExp(esc(tr('saves', { v: fmt.rs(0) }))))).toBeNull()
    has(tr('noOver', { cur: fmt.num(cd.current_kva) }))
    expect(screen.getByText(fmt.rs(cd.change.fee_rs!))).toBeTruthy()
  })

  it('says the Supply Code revision rule and the kVA it allows, cited beside it', async () => {
    const cd = data('kolhapur_medium')
    const rev = cd.current.revision!
    await show('kolhapur_medium')
    if (rev.triggered) {
      has(tr('revTriggered', { n: fmt.num(rev.worst_overruns), year: rev.worst_year ?? '', k: fmt.num(rev.trigger_overruns), kind: tr(`yearKind.${rev.year}`) }))
      has(tr(`revThen.${rev.revised_to}`, { kva: fmt.num(rev.revised_kva!) }))
    }
    expect(screen.getAllByText(new RegExp(esc(rev.source.split(',')[0]))).length).toBeGreaterThan(0)
  })

  it('tables every point of the cost curve, the current one included, and says why a point is not allowed', async () => {
    const cd = data('kolhapur_medium')
    await show('kolhapur_medium')
    const table = screen.getAllByRole('table')[0]
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.length).toBe(cd.curve.length)
    const now = cd.curve.findIndex((c) => c.cd_kva === cd.current_kva)
    expect(rows[now].textContent).toContain(`${fmt.num(cd.current_kva)} (${tr('now')})`)
    cd.curve.forEach((c, i) => expect(rows[i].textContent!.includes(tr('allowed'))).toBe(c.allowed))
    expect(rows.some((r) => r.textContent!.includes(tr('why.margin')))).toBe(true)
    expect(rows.find((r) => r.textContent!.startsWith(fmt.num(cd.recommended_kva)))!.textContent).toContain(tr('allowed'))
  })

  it('labels the margin an assumption and shows its sweep', async () => {
    const cd = data('kolhapur_medium')
    const pcts = cd.sweep.map((x) => x.headroom_pct)
    await show('kolhapur_medium')
    has(`ASSUMPTION, swept from ${fmt.num(Math.min(...pcts), 1)}% to ${fmt.num(Math.max(...pcts), 1)}%:`)
  })

  it('on a raise shows no lock-in, the raise clause and the furnace-rating floor, worded from their codes', async () => {
    const cd = data('agra_night')
    const c = cd.change
    expect(cd.direction).toBe('raise')
    expect(c.reduce_lock_in).toBeTruthy()                 // UPPCL has one, but it limits reductions only
    await show('agra_night')
    expect(screen.getByText(tr('lockInNone'))).toBeTruthy()
    expect(screen.queryByText(new RegExp(esc(tr(`lockInReduce.${c.reduce_lock_in!.buyout}`, lockVars(c.reduce_lock_in!)).slice(0, 30))))).toBeNull()
    expect(screen.getByText(tr(`effectText.${c.effect_code}`, vars(c.effect_params)))).toBeTruthy()
    has(`${fmt.num(c.lowest_allowed_kva!)} kVA (${tr(`lowestWhy.${c.lowest_allowed_why_code}`, vars(c.lowest_allowed_params))})`)
    has(`(${tr(`feeNote.${c.fee_note_code}`)})`)
    has(tr('effectSource', { src: [c.effect, c.effect_source].join('. ') }))   // the English, as the source line
  })

  it('on a reduction shows the tariff\'s lock-in on reductions', async () => {
    for (const key of ['agra_night', 'rajkot_shared3'] as const) {
      const cd = structuredClone(data(key))
      Object.assign(cd, { direction: 'lower', recommended_kva: cd.current_kva - 50 })
      await loadLang('en')
      const { unmount } = render(<I18nProvider lang="en"><Card cd={cd} /></I18nProvider>)
      const lock = cd.change.reduce_lock_in!
      expect(screen.getByText(tr(`lockInReduce.${lock.buyout}`, lockVars(lock)))).toBeTruthy()
      if (lock.buyout === 'minimum_charge_on_cut') expect(tr(`lockInReduce.${lock.buyout}`, lockVars(lock))).toContain('ASSUMPTION')   // GERC's larger cut
      unmount()
    }
  })

  it('words GERC\'s revision rule as it reads: overruns of 5% or more, the last financial year, the mean of the highest', async () => {
    const cd = structuredClone(data('rajkot_shared3'))
    const rev = cd.current.revision!
    expect(rev.period).toBe('last_financial')
    expect(rev.min_over_pct).toBeGreaterThan(0)
    Object.assign(rev, { triggered: true, worst_overruns: rev.trigger_overruns, revised_kva: cd.current_kva * 1.07 })
    await loadLang('en')
    const { unmount } = render(<I18nProvider lang="en"><Card cd={cd} /></I18nProvider>)
    const kind = tr(`yearKind.${rev.period}`)
    has(tr('revTriggeredPct', { n: fmt.num(rev.worst_overruns), year: rev.worst_year ?? '', k: fmt.num(rev.trigger_overruns), kind, p: fmt.num(rev.min_over_pct!) }))
    has(tr('revThen.mean_of_n', { n: fmt.num(rev.mean_of!.n), pick: tr(`meanPick.${rev.mean_of!.pick}`, { n: fmt.num(rev.mean_of!.n) }), kva: fmt.num(rev.revised_kva!) }))
    unmount()
    Object.assign(rev, { triggered: false, one_more_triggers: true })
    render(<I18nProvider lang="en"><Card cd={cd} /></I18nProvider>)
    has(tr('revNearPct', { year: rev.worst_year ?? '', k: fmt.num(rev.trigger_overruns), kind, p: fmt.num(rev.min_over_pct!) }))
  })

  it('gives the margin its two parts from the data, and its source', async () => {
    const cd = data('kolhapur_medium')
    const hb = cd.headroom_basis!
    await show('kolhapur_medium')
    has(`the billed power factor can run below the planned ${fmt.num(hb.pf_planned, 2)} (down to ${fmt.num(hb.pf_billed_low, 2)}, ${fmt.num(hb.pf_part_pct, 1)}%), and the meter has an accuracy class (${hb.meter_class}, ${fmt.num(hb.meter_part_pct, 1)}%)`)
    has(tr('marginSource', { src: hb.source }))
  })

  it('keeps contract demand without change terms, and says nothing about revision on a tariff without the rule', async () => {
    const cd = structuredClone(data('kolhapur_medium'))
    Object.assign(cd, { direction: 'keep', recommended_kva: cd.current_kva })
    cd.change.fee_rs = 0
    cd.current.revision = null
    cd.current.revision_triggered_with_margin = false
    await loadLang('en')
    render(<I18nProvider lang="en"><Card cd={cd} /></I18nProvider>)
    expect(screen.getByText(tr('lead.keep', { cur: fmt.num(cd.current_kva) }))).toBeTruthy()
    expect(screen.queryByText(tr('changeTitle'))).toBeNull()
    expect(screen.queryByText(/revision rule/)).toBeNull()
  })

  it('in Hindi too', async () => {
    const cd = data('kolhapur_medium')
    await show('kolhapur_medium', 'hi')
    const lv = { cur: fmt.num(cd.current_kva), rec: fmt.num(cd.recommended_kva) }
    expect(tr(`lead.${cd.direction}`, lv, 'hi')).not.toBe(tr(`lead.${cd.direction}`, lv))   // a Hindi string, not the English fallback
    expect(screen.getByText(tr(`lead.${cd.direction}`, lv, 'hi'))).toBeTruthy()
    expect(screen.getByText(tr('fee', undefined, 'hi'))).toBeTruthy()   // the application fee, not the demand or duty charge
    expect(tr('fee', undefined, 'hi')).toBe('आवेदन शुल्क')
    expect(tr('fee', undefined, 'mr')).toBe('अर्ज शुल्क')
  })

  for (const lang of ['en', 'hi', 'mr'] as Lang[]) {
    it(`labels each source by name, never by its data key (${lang})`, async () => {
      await show('kolhapur_medium', lang)
      const src = Object.entries(data('kolhapur_medium').sources).filter(([, v]) => v)
      expect(src.length).toBeGreaterThan(0)
      const dl = document.querySelector('details.g-details dl.r9-kv') as HTMLElement   // the sources list, not the change terms
      const terms = within(dl).getAllByRole('term').map((e) => e.textContent)
      expect(terms).toEqual(src.map(([k]) => tr(`srcKey.${k}`, undefined, lang)))
      for (const [k] of src) expect(dl.textContent).not.toContain(k)
    })
  }

  for (const lang of ['en', 'hi', 'mr'] as Lang[]) {
    it(`words the method and what is not modelled from their codes (${lang})`, async () => {
      const rp = { step_kva: 10, headroom_pct: 2.6, sweep_low_pct: 0, sweep_high_pct: 4, assumptions: ['step_kva', 'headroom_pct'] }
      const cd = { ...data('kolhapur_medium'), rule_code: 'lowest_safe_step', rule_params: rp,
        not_modelled_codes: ['more_room_plans', 'security_deposit'] } as ContractDemand
      await loadLang(lang)
      render(<I18nProvider lang={lang}><Card cd={cd} /></I18nProvider>)
      const f = makeFmt(lang)
      expect(screen.getByText(tr('ruleText.lowest_safe_step', { step_kva: f.num(10), headroom_pct: f.num(2.6, 1),
        sweep_low_pct: f.num(0), sweep_high_pct: f.num(4) }, lang))).toBeTruthy()
      expect(screen.getByText(tr('notModelled', { list: [tr('notModelledItem.more_room_plans', undefined, lang),
        tr('notModelledItem.security_deposit', undefined, lang)].join('; ') }, lang))).toBeTruthy()
      if (lang !== 'en') expect(document.body.textContent).not.toContain(cd.rule)
    })
  }

  it('keeps the English rule and list when the data carries no codes', async () => {
    const cd = { ...data('kolhapur_medium') } as ContractDemand
    delete cd.rule_code; delete cd.not_modelled_codes
    await loadLang('en')
    render(<I18nProvider lang="en"><Card cd={cd} /></I18nProvider>)
    expect(screen.getByText(cd.rule)).toBeTruthy()
    expect(screen.getByText(tr('notModelled', { list: cd.not_modelled.join('; ') }))).toBeTruthy()
  })
})
