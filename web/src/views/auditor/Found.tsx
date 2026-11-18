// "What we found" (redesign W4, frame 5): one row per measure, ranked by rupees a year, with its cost and
// payback, each formatted exactly as its own card formats it, so no new figure appears. Nothing is added up:
// the only total is the package the audit data holds. Contract demand is a note, since it is not a saving.
import { KCard, ProvChip, RankedBars, type Fmt, type RankedRow, type T } from '../../shell'
import { ecmKey } from './data'
import { yrs, type Audit } from './lib'
import { recommended, useSolar } from './Solar'

export function Found({ a, t, fmt, id }: { a: Audit; t: T; fmt: Fmt; id: string }) {
  const { block } = useSolar(a.tariff_id)
  const sun = block ? recommended(block, 'btm_zero_export') : undefined
  const solarLakh = (v: number) => (v < 0 ? `−${fmt.lakh(-v)}` : fmt.lakh(v))   // as the solar card writes it
  const rows: RankedRow[] = []
  if (sun) {
    rows.push({ key: 'solar', label: t('auditor.found.solar', { kwp: fmt.num(sun.kwp) }), note: t('auditor.found.solarNote'),
      value: sun.attribution_lakh.rooftop_pv, display: solarLakh(sun.attribution_lakh.rooftop_pv),
      cols: [fmt.lakh(sun.invest.capex_lakh), sun.invest.payback_yr == null ? t('auditor.solar.noPayback') : t('auditor.yrs', { v: fmt.num(sun.invest.payback_yr, 1) })] })
  }
  for (const e of a.ecm) {
    rows.push({ key: e.name, label: t(`auditor.ecm.${ecmKey(e.name)}`), value: e.saving_lakh_yr, display: fmt.lakh(e.saving_lakh_yr),
      cols: [fmt.lakh(e.capex_lakh), t('auditor.yrs', { v: yrs(fmt.num, e.payback_yr) })] })
  }
  const p = a.apfc
  if (p && p.saving_lakh_yr > 0) {
    rows.push({ key: 'apfc', label: t('auditor.found.apfc', { kvar: fmt.num(p.added_kvar) }), value: p.saving_lakh_yr, display: fmt.lakh(p.saving_lakh_yr, 2),
      cols: [fmt.lakh(p.capex_lakh, 2), p.payback_yr == null ? '·' : t('auditor.yrs', { v: fmt.num(p.payback_yr, 1) })] })
  }
  rows.push({ key: 'plan', label: t('auditor.schedRow'), value: a.scheduler.saving_lakh_yr, display: fmt.lakh(a.scheduler.saving_lakh_yr),
    cols: [fmt.lakh(0, 0), t('auditor.now')] })
  rows.sort((x, y) => y.value - x.value)   // display order only
  const cd = a.contract_demand
  const pk = a.package
  return (
    <KCard id={id} title={t('auditor.found.title')} chips={<><ProvChip kind="model" />{a.synthetic && <> <ProvChip kind="synthetic" /></>}</>}>
      <RankedBars caption={t('auditor.found.title')} rows={rows}
        head={[t('auditor.colMeasure'), t('auditor.colSaving'), t('auditor.colCapex'), t('auditor.colPayback')]} />
      {cd && (
        <p className="r9-found-note">
          <b>{t(`auditor.cdCard.lead.${cd.direction}`, { cur: fmt.num(cd.current_kva), rec: fmt.num(cd.recommended_kva) })}</b>{' '}
          {cd.direction !== 'keep' && (Math.round(cd.saving_rs_year) === 0   // as the contract demand card words it
            ? t('auditor.cdCard.costsNothing')
            : cd.saving_rs_year > 0 ? t('auditor.cdCard.saves', { v: fmt.rs(cd.saving_rs_year) }) : t('auditor.cdCard.costsMore', { v: fmt.rs(-cd.saving_rs_year) }))}
        </p>
      )}
      <p className="r9-sub">
        {t('auditor.found.alone')}{' '}
        {t('auditor.found.package', { name: t('auditor.package'), saving: fmt.lakh(pk.saving_lakh_yr), payback: t('auditor.yrs', { v: yrs(fmt.num, pk.payback_yr) }) })}{' '}
        {t(pk.passes_adeetie_energy_test ? 'auditor.adeetiePass' : 'auditor.adeetieFail', { cut: fmt.pct(pk.kwh_t_cut_pct), need: fmt.num(pk.adeetie_energy_pct) })}
      </p>
    </KCard>
  )
}
