// Wording that names its comparison: the benefit card's two whole-bill readings, the owner's example month
// and the M&V report (each names its baseline), and the cluster's CO2 range when its low end is an increase.
// Data: the bundled data/views.json (via the mock) and the M&V sample fixture; every expected number is read
// from them, so regenerated data needs no edit here.
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import views from '../data/views.json'
import mvSample from '../fixtures/proof/mv.json'
import type { Api } from '../shell/api/client'
import { mockApi } from '../shell/api/mock'
import { makeFmt } from '../shell/fmt'
import { I18nProvider, loadLang, translate, type Lang } from '../shell/i18n'
import { SessionProvider } from '../shell/session'
import { BenefitCard, reasonText } from '../views/auditor/Benefit'
import type { Benefit } from '../views/auditor/lib'
import { ClusterView } from '../views/cluster/Cluster'
import { OwnerCardView } from '../views/owner/OwnerCard'
import { MvView } from '../views/proof/Mv'

globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never

const nav = { query: new URLSearchParams(), navigate: () => {} }
async function show(node: React.ReactNode, a: Api = mockApi(), lang: Lang = 'en') {
  await loadLang(lang)
  render(<I18nProvider lang={lang}><SessionProvider api={a}>{node}</SessionProvider></I18nProvider>)
}
const KEY = 'kolhapur_medium'
const unit = (views.units as Record<string, { owner: { benefit: Benefit; calibration: { months: number } } }>)[KEY]

describe('saying what each figure is compared with', () => {
  for (const lang of ['en', 'hi', 'mr'] as Lang[]) {
    it(`benefit card (${lang}): both whole-bill readings say which floor they assume, and why the headline is the first`, async () => {
      await loadLang(lang)
      const t = (k: string, v?: Record<string, string | number>) => translate(lang, k, v)
      const fmt = makeFmt(lang)
      render(<I18nProvider lang={lang}><BenefitCard b={unit.owner.benefit} t={t} fmt={fmt} /></I18nProvider>)
      const r = unit.owner.benefit.reasons.find((x) => x.code === 'savings')!
      const p = r.params as { energy_pct: number; bill_pct: number; reading: string; other_bill_pct: number; other_reading: string }
      expect(p.reading).toBe('guard')
      const want = `${t('auditor.benefit.reason.savings', {
        energy: fmt.pct(p.energy_pct), bill: fmt.pct(p.bill_pct), reading: t('auditor.benefit.when.guard'),
        other: fmt.pct(p.other_bill_pct), otherReading: t('auditor.benefit.when.no_guard'),
      })} ${t('auditor.benefit.whyHeadline')}`
      // "larger" and the report's reason only when the no-guard reading is the larger one (the data decides)
      const larger = p.other_bill_pct > p.bill_pct
      expect(screen.getByText(larger ? `${want} ${t('auditor.benefit.whyLarger')} ${t('auditor.benefit.whyReport')}` : want)).toBeTruthy()
      expect(screen.getByText(fmt.pct(unit.owner.benefit.bill_saving_pct))).toBeTruthy()     // the hero is the first reading
    })
  }

  it('benefit card: says the no-guard saving is larger only on the units where it is', async () => {
    await loadLang('en')
    const t = (k: string, v?: Record<string, string | number>) => translate('en', k, v)
    const all = views.units as unknown as Record<string, { owner: { benefit: Benefit } }>
    const rs = Object.values(all).flatMap((u) => u.owner.benefit.reasons.filter((r) => r.code === 'savings'
      && (r.params as { reading: string }).reading === 'guard'))
    const big = (r: (typeof rs)[number]) => (r.params as { other_bill_pct: number; bill_pct: number }).other_bill_pct
      > (r.params as { bill_pct: number }).bill_pct
    expect(rs.some(big) && rs.some((r) => !big(r))).toBe(true)     // both cases are in the published data
    for (const r of rs) expect(reasonText(r, t, makeFmt('en')).includes(t('auditor.benefit.whyLarger'))).toBe(big(r))
  })

  it('benefit card: no savings-report sentence when both readings are the same', async () => {
    await loadLang('en')
    const t = (k: string, v?: Record<string, string | number>) => translate('en', k, v)
    const all = views.units as unknown as Record<string, { owner: { benefit: Benefit } }>
    const same = Object.values(all).map((u) => u.owner.benefit).find((b) => b.reasons.some((r) => r.code === 'savings'
      && (r.params as { other_bill_pct: number; bill_pct: number }).other_bill_pct <= (r.params as { bill_pct: number }).bill_pct))
    expect(same).toBeTruthy()
    render(<I18nProvider lang="en"><BenefitCard b={same!} t={t} fmt={makeFmt('en')} /></I18nProvider>)
    expect(screen.getByText(new RegExp(t('auditor.benefit.whyHeadline').slice(0, 30)))).toBeTruthy()
    expect(screen.queryByText(new RegExp(t('auditor.benefit.whyReport').slice(0, 30)))).toBeNull()
  })

  it("owner's example month names its baseline, beside the M&V report's", async () => {
    await show(<OwnerCardView params={{ unit: KEY }} {...nav} />)
    expect(await screen.findByText(translate('en', 'owner.exampleBasis', { months: unit.owner.calibration.months }))).toBeTruthy()
  })

  it('M&V report names its baseline, beside the owner card’s', async () => {
    const a = mockApi()
    a.units.mv = async () => mvSample as never
    await show(<MvView params={{ unit: KEY }} {...nav} />, a)
    expect(await screen.findByText(translate('en', 'proof.mv.basis'))).toBeTruthy()
    // the share's basis is written by the model as a phrase; on screen it starts as a sentence, the data unchanged
    const basis = (mvSample as unknown as { invoice: { share_basis: string } }).invoice.share_basis
    expect(basis[0]).toBe(basis[0].toLowerCase())
    expect(screen.getByText(basis[0].toUpperCase() + basis.slice(1))).toBeTruthy()
  })
})

describe('cluster CO2', () => {
  const c = views.cluster as unknown as { tco2_yr_flat: { low: number; high: number } }
  const fmt = makeFmt('en')
  const t = (k: string, v?: Record<string, string | number>) => translate('en', k, v)
  const side = (v: number) => (v < 0 ? t('cluster.co2More', { v: fmt.num(-v) }) : t('cluster.co2Less', { v: fmt.num(v) }))
  const withCluster = (flat: { low: number; high: number }) => {
    const a = mockApi()
    a.cluster = async () => ({ ...views.cluster, tco2_yr_flat: flat }) as never
    return a
  }

  it('words each end by its sign and says plainly when the low case adds CO2', async () => {
    const flat = c.tco2_yr_flat.low < 0 ? c.tco2_yr_flat : { low: -c.tco2_yr_flat.low - 1, high: c.tco2_yr_flat.high }
    await show(<ClusterView params={{}} {...nav} />, withCluster(flat))
    // the range is drawn as a bar whose accessible name is the tile's label and both ends, worded as before
    expect(await screen.findByRole('img', { name: `${t('cluster.co2Flat')}: ${fmt.range(flat.low, flat.high, side)}` })).toBeTruthy()
    expect(screen.getByText(`${t('cluster.co2FlatNote')} ${t('cluster.co2LowMore')}`)).toBeTruthy()
  })

  it('has no increase note when both ends save CO2', async () => {
    const flat = { low: Math.abs(c.tco2_yr_flat.low) + 1, high: c.tco2_yr_flat.high }
    await show(<ClusterView params={{}} {...nav} />, withCluster(flat))
    expect(await screen.findByRole('img', { name: `${t('cluster.co2Flat')}: ${fmt.range(flat.low, flat.high, side)}` })).toBeTruthy()
    expect(screen.getByText(t('cluster.co2FlatNote'))).toBeTruthy()
    expect(screen.queryByText(new RegExp(t('cluster.co2LowMore').slice(0, 30)))).toBeNull()
  })
})
