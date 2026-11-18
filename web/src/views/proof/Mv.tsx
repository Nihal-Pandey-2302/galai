// /u/:unit/mv: the savings verification report (mv.report: IPMVP Option C from the bills, ASHRAE
// Guideline 14 uncertainty). Live: GET /units/{id}/mv. Static demo: the precomputed report on
// synthetic bills, labelled simulated. Every figure is served; the page picks and formats.
import { useLoad } from '../../shell/data'
import { useArea, useI18n } from '../../shell/i18n'
import { unitName } from '../../shell/names'
import { useApi } from '../../shell/session'
import { ErrorBox, Loading, Marker, Page } from '../../shell/ui'
import type { ViewProps } from '../../shell/router'
import type { MvReport } from './types'
import './proof.css'

export function MvView(p: ViewProps) {
  return useArea('proof') ? <MvPage {...p} /> : null
}

function MvPage({ params }: ViewProps) {
  const { t } = useI18n()
  const api = useApi()
  const r = useLoad(() => api.units.mv(params.unit) as Promise<unknown> as Promise<MvReport>, [api, params.unit])
  const d = r.data
  return (
    <Page title={t('proof.mv.title')} sub={d?.unit_name ? unitName(t, d.unit_id, d.unit_name) : undefined}>
      {r.loading && <Loading />}
      {r.error && <ErrorBox error={r.error} onRetry={r.reload} />}
      {d && <Report r={d} />}
    </Page>
  )
}

// compliance values that are percentages (mv.report: savings, CV(RMSE), NMBE, uncertainty); the rest are month counts
const PCT = new Set(['savings_fraction', 'cv_rmse', 'nmbe', 'fsu_68', 'fsu'])

function Report({ r }: { r: MvReport }) {
  const { t, fmt } = useI18n()
  const T = r.total
  const conf = fmt.pct(100 * T.confidence, 0)
  const rs = (v: number) => fmt.rs(v)
  const kwh = (v: number) => fmt.kwh(v)
  return (
    <>
      <p className="pf-label">
        {r.synthetic && <Marker kind="synthetic" />} {r.label && <span>{t('proof.mv.simulated')}</span>}
        {r.sample && <span className="pf-sample"> {t('proof.sample')}</span>}
      </p>
      <p className="g-help">{t('proof.mv.lead', { from: r.method.baseline_period[0], to: r.method.baseline_period[1],
        rfrom: r.method.reporting_period[0], rto: r.method.reporting_period[1] })}</p>
      <p className="g-help">{t('proof.mv.basis')}</p>
      <p className="g-help">{t('proof.mv.basisAlert')}</p>

      <section className="g-card pf-headline" aria-labelledby="pf-mv-total">
        <h2 className="g-h2" id="pf-mv-total">{t('proof.mv.total', { n: T.months })}</h2>
        <p className="pf-big">{rs(T.avoided_rs)}</p>
        <p>{t('proof.mv.interval', { conf, lo: rs(T.avoided_rs_low), hi: rs(T.avoided_rs_high) })}
          {T.avoided_pct != null && <> {t('proof.mv.pct', { pct: fmt.pct(T.avoided_pct) })}</>}</p>
        {r.truth && <p className="g-help">{t('proof.mv.truth', { rs: rs(r.truth.avoided_rs) })} (<span lang="en">{r.truth.how}</span>)</p>}
        <p>{t('proof.mv.tod', { rs: rs(T.tod_shift_rs), lo: rs(T.tod_shift_rs_low), hi: rs(T.tod_shift_rs_high) })}</p>
        <p>{t('proof.mv.kwh', { kwh: kwh(T.avoided_kwh), lo: kwh(T.avoided_kwh_low), hi: kwh(T.avoided_kwh_high), conf })}</p>
        {T.avoided_kwh < 0 && <p className="g-help">{t('proof.mv.kwhNote')}</p>}
      </section>

      <section className="g-card" aria-labelledby="pf-mv-inv">
        <h2 className="g-h2" id="pf-mv-inv">{t('proof.mv.invoice.title')}</h2>
        <p className="pf-big">{rs(r.invoice.amount_due_rs)}</p>
        <p>{t(r.invoice.invoice_on === 'lower_bound' ? 'proof.mv.invoice.onLow' : 'proof.mv.invoice.onPoint',
          { share: fmt.pct(100 * r.invoice.share, 0), conf: fmt.pct(100 * r.invoice.lower_bound_confidence, 0) })}</p>
        {r.invoice.invoice_on === 'lower_bound' && r.invoice.avoided_rs_lower_bound < 0 && (
          <p>{t('proof.mv.invoice.belowZero', { conf: fmt.pct(100 * r.invoice.lower_bound_confidence, 0), low: rs(r.invoice.avoided_rs_lower_bound) })}</p>
        )}
        <p className="g-help">{t('proof.mv.invoice.alongside', { point: rs(r.invoice.on_point_estimate_rs), low: rs(r.invoice.on_lower_bound_rs) })}</p>
        <p className="g-help" lang="en">{r.invoice.share_basis}</p>
      </section>

      <section className="g-card" aria-labelledby="pf-mv-months">
        <h2 className="g-h2" id="pf-mv-months">{t('proof.mv.months')}</h2>
        <div className="pf-scroll" tabIndex={0}>
          <table className="g-table pf-table">
            <caption className="g-sr">{t('proof.mv.months')}</caption>
            <thead>
              <tr>
                <th scope="col">{t('proof.mv.col.month')}</th>
                <th scope="col" className="r">{t('proof.mv.col.baseline')}</th>
                <th scope="col" className="r">{t('proof.mv.col.actual')}</th>
                <th scope="col" className="r">{t('proof.mv.col.avoided')}</th>
                <th scope="col" className="r">{t('proof.mv.col.tod')}</th>
                <th scope="col" className="r">{t('proof.mv.col.demand')}</th>
              </tr>
            </thead>
            <tbody>
              {r.months.map((m) => (
                <tr key={m.month}>
                  <th scope="row">{m.month}</th>
                  <td className="r">{rs(m.baseline.rs)}</td>
                  <td className="r">{rs(m.actual.rs)}</td>
                  <td className="r"><b>{rs(m.avoided.rs)}</b></td>
                  <td className="r">{rs(m.decomposition.tod_shift_rs)}</td>
                  <td className="r">{rs(m.decomposition.demand_rs)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="g-help pf-narrow">{t('proof.mv.swipe')}</p>
        <p className="g-help">{t('proof.mv.monthsNote')}</p>
      </section>

      <section className="g-card" aria-labelledby="pf-mv-checks">
        <h2 className="g-h2" id="pf-mv-checks">{t('proof.mv.checks')}</h2>
        <ul className="pf-checks">
          {r.compliance.map((c) => (
            <li key={c.code} className={c.ok ? 'ok' : 'no'}>
              <span className={`pf-v pf-v-${c.ok ? 'ok' : 'bad'}`}>{t(c.ok ? 'proof.mv.pass' : 'proof.mv.fail')}</span>{' '}
              <b>{t(`proof.mv.check.${c.code}`)}</b>
              {c.value != null && <> ({PCT.has(c.code) ? fmt.pct(c.value, 2) : fmt.num(c.value, 0)})</>}
              <div className="g-tiny" lang="en">{c.rule}</div>
            </li>
          ))}
        </ul>
      </section>

      <section className="g-card" aria-labelledby="pf-mv-fit">
        <h2 className="g-h2" id="pf-mv-fit">{t('proof.mv.fit')}</h2>
        <dl className="pf-fit">
          {(['rs', 'kwh'] as const).map((k) => {
            const f = r.method.fit[k]
            return (
              <div key={k}>
                <dt>{t(`proof.mv.fitOf.${k}`)}</dt>
                <dd>{t('proof.mv.fitLine', { n: f.n, r2: fmt.num(f.r2, 3), cv: fmt.pct(f.cv_rmse_pct, 2), nmbe: fmt.pct(f.nmbe_pct, 3) })}</dd>
              </div>
            )
          })}
        </dl>
        <details className="g-details">
          <summary>{t('proof.mv.method')}</summary>
          <p lang="en"><b>{r.method.name}</b></p>
          <p lang="en">{r.method.model}</p>
          <p lang="en">{r.method.uncertainty}</p>
          <p>{t('proof.mv.routine')}: <span lang="en">{r.method.adjustments.routine.join('; ')}</span></p>
          <p>{t('proof.mv.notAdjusted')}: <span lang="en">{r.method.adjustments.not_adjusted.join('; ')}</span></p>
          <p lang="en">{r.invoice.note}</p>
          <h3 className="g-h3">{t('proof.mv.sources')}</h3>
          <ul className="pf-list" lang="en">
            {Object.entries(r.method.sources).map(([k, v]) => <li key={k}><b>{k}</b>: {v}</li>)}
          </ul>
        </details>
      </section>
    </>
  )
}
