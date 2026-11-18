import { Fragment } from 'react'
import { Card, clusterName, ErrorBox, Loading, Marker, tOr, unitName, useApi, useI18n, useLoad, type ViewProps } from '../../shell'
import { useAuditData } from './data'
import { Benchmark, Calibration, Flags, Retrofits } from './Workbench'
import { ownerCardOf } from './lib'
import { QuickAudit } from './Quick'
import './row9.css'

/** The pre-DPR for the auditor (docs/PRODUCT.md 3.4): one printable A4 document
 *  built from the unit's own profile and bills. A BEE-empanelled auditor writes the DPR. */
export function DprView({ params }: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const d = useAuditData(params.unit)
  const sav = useLoad(() => api.units.savings(params.unit), [api, params.unit])
  if (d.error) return <ErrorBox error={d.error} onRetry={d.audit.reload} />
  if (d.loading || sav.loading) return <Loading />
  const a = d.audit.data!
  const u = d.unit.data
  const f = d.f
  const card = ownerCardOf(sav.data)
  const p = f?.profile
  if (a.status === 'computing' || a.status === 'quick') {     // views.json audits carry no status: they are full
    return (
      <div className="r9 r9-dpr">
        <h1 className="g-h1">{t('auditor.dprTitle')}</h1>
        <p className="r9-sub">{u?.name} {a.synthetic && <Marker kind="synthetic" />}</p>
        <QuickAudit a={a} t={t} fmt={fmt} />
      </div>
    )
  }
  return (
    <div className="r9 r9-dpr">
      <header>
        <h1 className="g-h1">{t('auditor.dprTitle')}</h1>
        <p className="r9-sub">{u ? unitName(t, u.fleet_key, u.name) : a.unit} · {clusterName(t, u?.cluster ?? f?.cluster)} · {a.tariff_id} {a.synthetic && <Marker kind="synthetic" />}</p>
        <p className="r9-muted">{t('auditor.dprWho')}</p>
        <p className="r9-noprint"><button className="g-btn g-btn-primary" onClick={() => window.print()}>{t('auditor.print')}</button></p>
      </header>

      {p && (
        <Card title={t('auditor.dpr1')}>
          <dl className="r9-kv">
            <dt>{t('auditor.goodTMonth')}</dt><dd>{fmt.t(p.good_t_month, 0)}</dd>
            <dt>{t('auditor.opDays')}</dt><dd>{fmt.num(p.operating_days)}</dd>
            <dt>{t('auditor.shifts')}</dt><dd>{p.shifts.map((x) => x.join('-')).join(', ')}</dd>
            <dt>{t('auditor.cd')}</dt><dd>{fmt.kva(p.contract_demand_kva)}</dd>
            <dt>{t('auditor.pf')}</dt><dd>{fmt.num(p.pf, 2)}</dd>
            <dt>{t('auditor.supplies')}</dt><dd>{p.supplies.map((x) => `${x.id}: ${t(`auditor.supply.${x.kind}`)}${x.kw ? `, ${fmt.kw(x.kw)}` : ''}`).join('; ')}</dd>
          </dl>
          <table>
            <thead><tr><th>{t('auditor.furnace')}</th><th className="r">{t('auditor.capT')}</th><th className="r">kW</th><th>{t('auditor.type')}</th><th>{t('auditor.lid')}</th></tr></thead>
            <tbody>{p.furnaces.map((x) => <tr key={x.id}><td>{x.id}</td><td className="r">{fmt.num(x.capacity_t, 2)}</td><td className="r">{fmt.num(x.rated_kw)}</td>
              <td>{t(`auditor.ftype.${x.type}`)}</td><td>{t(x.has_lid ? 'auditor.yes' : 'auditor.no')}</td></tr>)}</tbody>
          </table>
        </Card>
      )}

      <Benchmark a={a} t={t} fmt={fmt} />
      {f && <Calibration f={f} t={t} fmt={fmt} />}
      <Flags a={a} t={t} fmt={fmt} />
      <Retrofits a={a} t={t} fmt={fmt} print />

      <Card title={t('auditor.mvTitle')}>
        <p>{t('auditor.mvBody', { months: card?.calibration.months ?? '·' })}</p>
        {card && (
          <div className="r9-two">
            <div><b>{t('auditor.mvNormalised')}</b><ul>{card.savings.normalised.map((x) => <li key={x} className="r9-src">{x}</li>)}</ul></div>
            <div><b>{t('auditor.mvNot')}</b><ul>{card.savings.not_normalised.map((x) => <li key={x} className="r9-src">{x}</li>)}</ul></div>
          </div>
        )}
      </Card>

      <Card title={t('auditor.dprSources')}>
        <p className="r9-muted">{t('auditor.dprAssumption')}</p>
        <dl className="r9-kv">{Object.entries(a.sources).map(([k, x]) => <Fragment key={k}><dt title={k}>{tOr(t, `auditor.srcName.${k}`, k)}</dt><dd className="r9-src">{x}</dd></Fragment>)}</dl>
      </Card>
    </div>
  )
}
