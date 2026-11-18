import { Fragment } from 'react'
import { Card, Drawer, ErrorBox, Loading, Marker, Page, shortName, unitName, useApi, useI18n, useLoad, useSession, type ViewProps } from '../../shell'
import { RangeRows, TableView } from '../auditor/charts'
import { signed, type ClusterView as CV } from '../auditor/lib'
import '../auditor/row9.css'
import { GridValueCard } from './GridValue'

/** Cluster and grid view (P5): bottom-up ranges from the synthetic Kolhapur units,
 *  scaled by sourced tonnage and induction-share ends. Numbers: GET /cluster
 *  (views.cluster); the view only formats them. */
export function ClusterView({ navigate }: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const { role } = useSession()
  // the static demo opens a unit's workbench as the demo auditor (as the tour's links do); the live system asks to sign in
  const asAuditor = api.mode === 'mock' && role !== 'auditor' ? '?as=auditor' : ''
  const res = useLoad(() => api.cluster() as Promise<unknown> as Promise<CV>, [api])
  if (res.error) return <ErrorBox error={res.error} onRetry={res.reload} />
  if (res.loading) return <Loading />
  const c = res.data!
  const sc = c.scale
  const tonnes = (v: number) => fmt.num(v)
  /** a CO2 change worded by its sign: "286 t more" (the plans add CO2), "1,227 t less" */
  const co2 = (v: number) => (v < 0 ? t('cluster.co2More', { v: tonnes(-v) }) : t('cluster.co2Less', { v: tonnes(v) }))
  return (
    <Page title={t('cluster.title', { cluster: c.cluster })}
      sub={<>{t('cluster.sub', { n: c.synthetic_units.length })} <Marker kind="model" /> <Marker kind="synthetic" /></>}>
      <div className="r9">
        <Card tone="galai">
          <div className="r9-tiles">
            <div className="r9-tile"><div className="k">{t('cluster.rs')}</div>
              <div className="v">{fmt.range(c.rs_cr_yr.low, c.rs_cr_yr.high, (v) => fmt.crore(v))}</div>
              <div className="s">{t('cluster.rsNote')}</div></div>
            <div className="r9-tile"><div className="k">{t('cluster.mw', { zone: c.evening_peak_mw.zone })}</div>
              <div className="v">{fmt.range(c.evening_peak_mw.low, c.evening_peak_mw.high, (v) => fmt.mw(v))}</div>
              <div className="s">{t('cluster.mwNote')}</div></div>
            <div className="r9-tile"><div className="k">{t('cluster.co2Flat')}</div>
              <div className="v">{fmt.range(c.tco2_yr_flat.low, c.tco2_yr_flat.high, co2)}</div>
              <div className="s">{t('cluster.co2FlatNote')}{c.tco2_yr_flat.low < 0 ? ` ${t('cluster.co2LowMore')}` : ''}</div></div>
            <div className="r9-tile"><div className="k">{t('cluster.co2Hourly')} <span className="r9-tag">{t('cluster.upside')}</span></div>
              <div className="v">{fmt.range(c.tco2_yr_hourly_upside.low, c.tco2_yr_hourly_upside.high, tonnes)}</div>
              <div className="s">{t('cluster.co2HourlyNote')}</div></div>
          </div>
          <p className="r9-muted">{t('cluster.basis')}</p>
        </Card>

        {c.grid ? <GridValueCard g={c.grid} /> : null}

        <Card title={t('cluster.scaleTitle')}>
          <div className="r9-scroll" tabIndex={0}>
            <table>
              <thead><tr><th>{t('cluster.colItem')}</th><th className="r">{t('cluster.low')}</th><th className="r">{t('cluster.high')}</th><th>{t('cluster.colSource')}</th></tr></thead>
              <tbody>
                <tr><td>{t('cluster.units')}</td><td className="r">{fmt.num(sc.units.low)}</td><td className="r">{fmt.num(sc.units.high)}</td><td className="r9-src">{sc.units.source}</td></tr>
                <tr><td>{t('cluster.tonnes')}</td><td className="r">{fmt.num(sc.good_t_yr.low)}</td><td className="r">{fmt.num(sc.good_t_yr.high)}</td><td className="r9-src">{sc.good_t_yr.source}</td></tr>
                <tr><td>{t('cluster.induction')}</td><td className="r">{fmt.pct(100 * sc.induction_share.low, 0)}</td><td className="r">{fmt.pct(100 * sc.induction_share.high, 0)}</td>
                  <td className="r9-src"><span className="r9-tag warn">{t('cluster.conflict')}</span> {sc.induction_share.source}</td></tr>
                <tr><td><b>{t('cluster.inductionT')}</b></td><td className="r"><b>{fmt.num(c.induction_good_t_yr.low)}</b></td><td className="r"><b>{fmt.num(c.induction_good_t_yr.high)}</b></td>
                  <td className="r9-src">{t('cluster.inductionTNote')}</td></tr>
              </tbody>
            </table>
          </div>
          <p className="r9-muted">{t('cluster.unitsNote')}</p>
        </Card>

        <Card title={t('cluster.unitsTitle')}>
          <p className="r9-sub">{t('cluster.unitsSub')}</p>
          {c.replan_node_limit ? <p className="r9-muted">{t('auditor.workLimit', { n: fmt.num(c.replan_node_limit) })}</p> : null}
          <RangeRows rows={Object.entries(c.units).map(([k, u]) => ({ label: shortName(unitName(t, k, u.name)), dist: u.rs_t_saving_pct }))}
            fmt={(v) => signed(v, fmt.pct)} zeroLabel={t('cluster.zero')} />
          <TableView label={t('cluster.table')}
            head={[t('cluster.colUnit'), t('cluster.colRsT'), t('cluster.colKwhT'), t('cluster.colMw', { zone: c.evening_peak_mw.zone }), t('cluster.colMwMt')]}
            rows={Object.entries(c.units).map(([k, u]) => [
              <a key={k} href={`#/u/${k}/workbench${asAuditor}`} onClick={(e) => { e.preventDefault(); navigate(`/u/${k}/workbench${asAuditor}`) }}>{unitName(t, k, u.name)}</a>,
              fmt.rs(u.rs_t_saving), fmt.num(u.kwh_t_saving, 2), fmt.num(u.shift.shifted_mw, 3), fmt.num(u.mw_per_mt_yr, 1)])} />
        </Card>

        <nav className="r9-links">
          <a href="#/pilot" onClick={(e) => { e.preventDefault(); navigate('/pilot') }}>{t('cluster.toPilot')}</a>
        </nav>

        <Drawer title={t('cluster.defsTitle')}>
          <dl className="r9-kv">{Object.entries(c.definitions).map(([k, d]) => <Fragment key={k}><dt>{t(`cluster.def.${k}`)}</dt><dd className="r9-src">{d}</dd></Fragment>)}</dl>
        </Drawer>
      </div>
    </Page>
  )
}
