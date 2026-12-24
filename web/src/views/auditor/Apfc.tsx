// APFC panel (P12): what holding a better power factor would have saved on the unit's own bills, each
// month re-billed with the bill engine at its own PF and at the target (apfc.row). A cost lever, not an
// energy saving: kWh does not change, so it sits outside the retrofit package and ADEETIE's energy test.
// Nothing is computed here: every number is a field of audit.apfc; the view picks and formats.
import { Marker, type Fmt, type T } from '../../shell'
import { Box, type FoldAt } from './Fold'
import { SchneiderClass } from './Schneider'
import { signed, type Apfc } from './lib'

export function ApfcCard({ p, synthetic, adeetiePct, t, fmt, fold }: { p: Apfc; synthetic: boolean; adeetiePct: number; t: T; fmt: Fmt; fold?: FoldAt }) {
  const pf = (v: number) => fmt.num(v, 3)
  const lakh = (v: number) => fmt.lakh(v, 2)
  const yr = (v: number) => fmt.num(v, 1)
  const sweep = [...p.sweep].sort((a, b) => a.target_pf - b.target_pf)
  const unit = p.billing_unit === 'kVAh' ? 'kvah' : 'kwh'
  const lead = p.payback_yr != null
    ? t('auditor.apfcCard.lead', { kvar: fmt.num(p.added_kvar), target: fmt.num(p.target_pf, 2), saving: lakh(p.saving_lakh_yr), capex: lakh(p.capex_lakh), payback: yr(p.payback_yr) })
    : t('auditor.apfcCard.leadNoSaving', { kvar: fmt.num(p.added_kvar), target: fmt.num(p.target_pf, 2) })
  return (
    <Box fold={fold} title={t('auditor.apfcCard.title')} prov={synthetic ? 'synthetic' : 'measured'} line={lead}>
      {!fold && <p className="r9-action">{lead}</p>}
      <SchneiderClass id="apfc" t={t} />
      <p className="r9-muted">{t('auditor.apfcCard.ranges', {
        saving: fmt.span(lakh(p.saving_lakh_yr_range[0]), lakh(p.saving_lakh_yr_range[1])),
        capex: fmt.span(lakh(p.capex_lakh_range[0]), lakh(p.capex_lakh_range[1])),
        payback: p.payback_yr_range ? fmt.span(yr(p.payback_yr_range[0]), yr(p.payback_yr_range[1])) : '-',
      })}</p>
      <dl className="r9-kv">
        <dt>{t('auditor.apfcCard.pfNow')}</dt>
        <dd>{t('auditor.apfcCard.pfNowVal', { pf: pf(p.pf_mean), n: fmt.num(p.months) })} <Marker kind={synthetic ? 'synthetic' : 'measured'} />{' '}
          {p.pf_source_code === 'synthetic'
            ? <>{t('auditor.apfcCard.pfFrom.synthetic', { pf: p.pf_assumed != null ? fmt.num(p.pf_assumed, 2) : '-' })} <Marker kind="assumption" /></>
            : t('auditor.apfcCard.pfFrom.bills')}</dd>
        <dt>{t('auditor.apfcCard.target')}</dt>
        <dd>{fmt.num(p.target_pf, 2)} <Marker kind="assumption" /> <span className="r9-src">{p.sources.target}</span></dd>
        <dt>{t('auditor.apfcCard.size')}</dt>
        <dd>{t('auditor.apfcCard.sizeVal', { kvar: fmt.num(p.added_kvar), kw: fmt.num(p.peak_kw) })}</dd>
      </dl>
      <p>{t(`auditor.apfcCard.cuts.${unit}`)} {t('auditor.apfcCard.notEnergy', { pct: fmt.num(adeetiePct) })}</p>

      <div className="r9-scroll">
        <table>
          <thead><tr><th>{t('auditor.apfcCard.colItem')}</th><th className="r">{t('auditor.apfcCard.colNow', { pf: pf(p.pf_mean) })}</th><th className="r">{t('auditor.apfcCard.colAt', { pf: fmt.num(p.target_pf, 2) })}</th></tr></thead>
          <tbody>
            <tr><td><b>{t('auditor.apfcCard.yearBill')}</b></td><td className="r"><b>{fmt.rs(p.current_year_rs)}</b></td><td className="r"><b>{fmt.rs(p.year_rs)}</b></td></tr>
          </tbody>
        </table>
      </div>
      <ul className="r9-causes">
        <li><span>{t('auditor.apfcCard.demandCut')}</span><b>{fmt.rs(p.demand_cut_rs)}</b></li>
        {p.billing_unit === 'kWh' && (
          <>
            <li><span>{t('auditor.apfcCard.pfClauseNow')}</span><b>{signed(p.current_pf_adjustment_rs, (v) => fmt.rs(v))}</b></li>
            <li><span>{t('auditor.apfcCard.pfClauseCut')}</span><b>{fmt.rs(p.pf_adjustment_cut_rs)}</b></li>
          </>
        )}
      </ul>
      {p.billing_unit === 'kWh' && <p className="r9-muted">{t('auditor.apfcCard.pfClauseSign')}</p>}

      <h3 className="g-h3 r9-subhead">{t('auditor.apfcCard.sweepTitle')}</h3>
      <div className="r9-scroll">
        <table>
          <thead><tr><th>{t('auditor.apfcCard.colTarget')}</th><th className="r">{t('auditor.apfcCard.size')}</th><th className="r">{t('auditor.apfcCard.colCapex')}</th><th className="r">{t('auditor.apfcCard.colSaving')}</th><th className="r">{t('auditor.apfcCard.colPayback')}</th></tr></thead>
          <tbody>
            {sweep.map((x) => (
              <tr key={x.target_pf}><td>{fmt.num(x.target_pf, 2)}</td><td className="r">{fmt.num(x.added_kvar)}</td><td className="r">{lakh(x.capex_lakh)}</td><td className="r">{lakh(x.saving_lakh_yr)}</td><td className="r">{x.payback_yr == null ? '-' : yr(x.payback_yr)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="r9-muted">{t('auditor.apfcCard.cluster', { src: p.sources.cluster })}</p>

      <details className="g-details">
        <summary>{t('auditor.apfcCard.sources')}</summary>
        <p className="r9-src">{p.basis}</p>
        <p className="r9-src">{t('auditor.apfcCard.pfSource', { src: p.pf_source })}</p>
        <p className="r9-src">{t('auditor.apfcCard.clause', { src: p.pf_clause })}</p>
        <p className="r9-src">{p.sources.price}</p>
        <p className="r9-src">{p.sources.sizing}</p>
      </details>
    </Box>
  )
}
