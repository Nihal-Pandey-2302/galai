import { Fragment } from 'react'
import { clusterName, Drawer, ErrorBox, HowWeKnow, KCard, Loading, PageHeader, ProvChip, StateChip, Tiles, shortName, unitName, useApi, useI18n, useLoad, useSession, type ViewProps } from '../../shell'
import { RangeRows, TableView } from '../auditor/charts'
import { signed, type ClusterView as CV } from '../auditor/lib'
import '../auditor/row9.css'
import { GridValueCard } from './GridValue'
import { RangeTile } from './RangeTile'
import './cluster.css'

/** Cluster and grid view (P5): bottom-up ranges from the synthetic Kolhapur units,
 *  scaled by sourced tonnage and induction-share ends. Numbers: GET /cluster
 *  (views.cluster); the view only formats them and scales the bars. */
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
  const aria = (label: string, lo: string, hi: string) => `${label}: ${t('common.range', { lo, hi })}`
  const crore = (v: number) => fmt.crore(v)
  const mw = (v: number) => fmt.mw(v)
  const rsLabel = t('cluster.rs'), mwLabel = t('cluster.mw', { zone: c.evening_peak_mw.zone })
  const flatLabel = t('cluster.co2Flat'), hourlyLabel = t('cluster.co2Hourly')
  return (
    <section className="cl-page">
      <PageHeader title={t('cluster.title', { cluster: clusterName(t, c.cluster) })} sub={t('cluster.sub', { n: c.synthetic_units.length })}
        chips={<><ProvChip kind="model" /> <ProvChip kind="synthetic" /></>} />

      <KCard>
        <Tiles>
          <RangeTile label={rsLabel} low={c.rs_cr_yr.low} high={c.rs_cr_yr.high} fmt={crore}
            aria={aria(rsLabel, crore(c.rs_cr_yr.low), crore(c.rs_cr_yr.high))} />
          <RangeTile label={mwLabel} low={c.evening_peak_mw.low} high={c.evening_peak_mw.high} fmt={mw}
            aria={aria(mwLabel, mw(c.evening_peak_mw.low), mw(c.evening_peak_mw.high))} />
          <RangeTile label={flatLabel} low={c.tco2_yr_flat.low} high={c.tco2_yr_flat.high} fmt={co2}
            aria={aria(flatLabel, co2(c.tco2_yr_flat.low), co2(c.tco2_yr_flat.high))} />
          <RangeTile label={hourlyLabel} chip={<StateChip>{t('cluster.upside')}</StateChip>}
            low={c.tco2_yr_hourly_upside.low} high={c.tco2_yr_hourly_upside.high} fmt={tonnes}
            aria={aria(hourlyLabel, tonnes(c.tco2_yr_hourly_upside.low), tonnes(c.tco2_yr_hourly_upside.high))} />
        </Tiles>
        {/* what each figure is, under the tiles, in the tiles' order */}
        <ul className="cl-notes">
          <li><b>{rsLabel}</b>: <span>{t('cluster.rsNote')}</span></li>
          <li><b>{mwLabel}</b>: <span>{t('cluster.mwNote')}</span></li>
          <li><b>{flatLabel}</b>: <span>{t('cluster.co2FlatNote')}{c.tco2_yr_flat.low < 0 ? ` ${t('cluster.co2LowMore')}` : ''}</span></li>
          <li><b>{hourlyLabel}</b>: <span>{t('cluster.co2HourlyNote')}</span></li>
        </ul>
        <p className="cl-muted">{t('cluster.basis')}</p>
      </KCard>

      {c.grid ? <GridValueCard g={c.grid} /> : null}

      <KCard title={t('cluster.scaleTitle')}>
        <div className="r9-scroll" tabIndex={0}>
          <table>
            <thead><tr><th>{t('cluster.colItem')}</th><th className="r">{t('cluster.low')}</th><th className="r">{t('cluster.high')}</th></tr></thead>
            <tbody>
              <tr><td>{t('cluster.units')}</td><td className="r">{fmt.num(sc.units.low)}</td><td className="r">{fmt.num(sc.units.high)}</td></tr>
              <tr><td>{t('cluster.tonnes')}</td><td className="r">{fmt.num(sc.good_t_yr.low)}</td><td className="r">{fmt.num(sc.good_t_yr.high)}</td></tr>
              <tr><td>{t('cluster.induction')} <StateChip tone="warn">{t('cluster.conflict')}</StateChip></td>
                <td className="r">{fmt.pct(100 * sc.induction_share.low, 0)}</td><td className="r">{fmt.pct(100 * sc.induction_share.high, 0)}</td></tr>
              <tr><td><b>{t('cluster.inductionT')}</b></td><td className="r"><b>{fmt.num(c.induction_good_t_yr.low)}</b></td><td className="r"><b>{fmt.num(c.induction_good_t_yr.high)}</b></td></tr>
            </tbody>
          </table>
        </div>
        <p className="cl-muted">{t('cluster.inductionTNote')} {t('cluster.unitsNote')}</p>
        <HowWeKnow summary={t('auditor.sourcesTitle')}>
          <p><b>{t('cluster.units')}</b>: {sc.units.source}</p>
          <p><b>{t('cluster.tonnes')}</b>: {sc.good_t_yr.source}</p>
          <p><b>{t('cluster.induction')}</b> ({t('cluster.conflict')}): {sc.induction_share.source}</p>
        </HowWeKnow>
      </KCard>

      <KCard title={t('cluster.unitsTitle')}>
        <p className="cl-sub">{t('cluster.unitsSub')}</p>
        {c.replan_node_limit ? <p className="cl-muted">{t('auditor.workLimit', { n: fmt.num(c.replan_node_limit) })}</p> : null}
        <RangeRows rows={Object.entries(c.units).map(([k, u]) => ({ label: shortName(unitName(t, k, u.name)), dist: u.rs_t_saving_pct }))}
          fmt={(v) => signed(v, fmt.pct)} zeroLabel={t('cluster.zero')} />
        <TableView label={t('cluster.table')}
          head={[t('cluster.colUnit'), t('cluster.colRsT'), t('cluster.colKwhT'), t('cluster.colMw', { zone: c.evening_peak_mw.zone }), t('cluster.colMwMt')]}
          rows={Object.entries(c.units).map(([k, u]) => [
            <a key={k} href={`#/u/${k}/workbench${asAuditor}`} onClick={(e) => { e.preventDefault(); navigate(`/u/${k}/workbench${asAuditor}`) }}>{unitName(t, k, u.name)}</a>,
            fmt.rs(u.rs_t_saving), fmt.num(u.kwh_t_saving, 2), fmt.num(u.shift.shifted_mw, 3), fmt.num(u.mw_per_mt_yr, 1)])} />
      </KCard>

      <nav className="r9-links">
        <a href="#/pilot" onClick={(e) => { e.preventDefault(); navigate('/pilot') }}>{t('cluster.toPilot')}</a>
      </nav>

      <Drawer title={t('cluster.defsTitle')}>
        <dl className="r9-kv">{Object.entries(c.definitions).map(([k, d]) => <Fragment key={k}><dt>{t(`cluster.def.${k}`)}</dt><dd className="r9-src">{d}</dd></Fragment>)}</dl>
      </Drawer>
    </section>
  )
}
