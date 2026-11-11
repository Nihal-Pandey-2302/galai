// The workbench's contract demand card (P11) on contract.recommend() of three synthetic fleet units'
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

  it('gives the change terms: UPPCL\'s lock-in and the furnace-rating floor', async () => {
    const cd = data('agra_night')
    await show('agra_night')
    expect(screen.getByText(tr('lockInMonths', { n: fmt.num(cd.change.lock_in_months!) }))).toBeTruthy()
    expect(screen.getByText(new RegExp(`^${esc(fmt.num(cd.change.lowest_allowed_kva!))} kVA`))).toBeTruthy()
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
    const vars = { cur: fmt.num(cd.current_kva), rec: fmt.num(cd.recommended_kva) }
    expect(tr(`lead.${cd.direction}`, vars, 'hi')).not.toBe(tr(`lead.${cd.direction}`, vars))   // a Hindi string, not the English fallback
    expect(screen.getByText(tr(`lead.${cd.direction}`, vars, 'hi'))).toBeTruthy()
  })
})
