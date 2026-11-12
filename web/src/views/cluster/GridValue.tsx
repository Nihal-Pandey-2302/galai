import { Card, Marker, useI18n } from '../../shell'
import type { GridValue, PriceSet } from '../auditor/lib'

const SET_CODES = new Set(['exchange_mcp_by_time', 'merc_allowed_short_term'])

/** Value to the grid (P13): what the evening load the plans move is worth to the buyer of the power,
 *  and what it is not. Numbers: views.cluster.grid (galai.grid); the card only formats them. */
export function GridValueCard({ g }: { g: GridValue }) {
  const { t, fmt } = useI18n()
  const hm = (h: number) => (h >= 24 ? '24:00' : fmt.time(Math.round(h * 4)))
  const hours = (a: number, b: number) => fmt.span(hm(a), hm(b))
  const sets = Object.entries(g.price_sets)
  const cuts = [...new Set(sets.flatMap(([, s]) => s.rs_kwh.flatMap(([a, b]) => [a, b])))].sort((x, y) => x - y)
  const bands = cuts.slice(1).map((b, i) => [cuts[i], b] as const)
  const price = (s: PriceSet, a: number, b: number) => s.rs_kwh.find(([lo, hi]) => lo <= a && b <= hi)?.[2] ?? null
  const mwh = (v: number) => `${fmt.num(v)} MWh`
  const peak = { mw: fmt.num(g.state_peak.mw), time: g.state_peak.time, date: g.state_peak.date }
  const order = [g.headline_set, ...sets.map(([k]) => k).filter((k) => k !== g.headline_set)]
  const rw = g.reserve_window_mw
  const checks = Object.values(g.basis_check ?? {}).filter((c) => c.ratio !== null)
  // a price set's label from its code: Rs per kWh figures (params *_rs_kwh) print as money; the English label otherwise
  const setLabel = (s: PriceSet) => (s.code && SET_CODES.has(s.code)
    ? t(`cluster.grid.setLabel.${s.code}`, Object.fromEntries(Object.entries(s.params ?? {}).map(([n, v]) =>
      (typeof v === 'number' ? [n.replace(/_rs_kwh$/, ''), fmt.rs(v, 2)] : [n, v]))))
    : s.label)
  return (
    <Card title={t('cluster.grid.title')}>
      <p className="r9-sub">{t('cluster.grid.sub', { n: g.units.length })} <Marker kind="model" /> <Marker kind="synthetic" /></p>
      <div className="r9-tiles">
        {order.map((k, i) => <div key={k} className="r9-tile"><div className="k">{t(`cluster.grid.rsSet.${k}`)}</div>
          <div className="v">{fmt.range(g.rs_cr_yr_by_price_set[k].low, g.rs_cr_yr_by_price_set[k].high, (v) => fmt.crore(v))}</div>
          <div className="s">{t(i === 0 ? 'cluster.grid.rsNote' : 'cluster.grid.rsAltNote')}</div></div>)}
        <div className="r9-tile"><div className="k">{t('cluster.grid.mwh', { hours: hours(g.evening_mwh_yr.start_h, g.evening_mwh_yr.end_h) })}</div>
          <div className="v">{fmt.range(g.evening_mwh_yr.low, g.evening_mwh_yr.high, mwh)}</div>
          <div className="s">{t('cluster.grid.mwhNote')}</div></div>
        <div className="r9-tile"><div className="k">{t('cluster.grid.reserve', { hours: hours(g.reserve_window_mw.start_h, g.reserve_window_mw.end_h) })}</div>
          <div className="v">{fmt.range(rw.low, rw.high, (v) => fmt.mw(v))}</div>
          <div className="s">{t('cluster.grid.reserveNote')}</div></div>
      </div>
      <div className="r9-scroll" tabIndex={0}>
        <table>
          <thead><tr><th>{t('cluster.grid.hours')}</th>
            {sets.map(([k]) => <th key={k} className="r">{t('cluster.grid.colSet', { set: t(`cluster.grid.set.${k}`) })}</th>)}</tr></thead>
          <tbody>
            {bands.map(([a, b]) => <tr key={a}><td>{hours(a, b)}</td>
              {sets.map(([k, s]) => { const p = price(s, a, b); return <td key={k} className="r">{p === null ? t('cluster.grid.unpriced') : fmt.num(p, 2)}</td> })}</tr>)}
            <tr><td><b>{t('cluster.grid.perYear')}</b></td>
              {sets.map(([k]) => <td key={k} className="r"><b>{fmt.range(g.rs_cr_yr_by_price_set[k].low, g.rs_cr_yr_by_price_set[k].high, (v) => fmt.crore(v))}</b></td>)}</tr>
          </tbody>
        </table>
      </div>
      {rw.share_of_usual_pct ? <p className="r9-muted">{t('cluster.grid.reserveShare', {
        share: fmt.range(rw.share_of_usual_pct.low, rw.share_of_usual_pct.high, (v) => fmt.pct(v, 0)),
        usual: fmt.range(rw.usual_low, rw.usual_high, (v) => fmt.mw(v)) })} {rw.capacity_bound === null ? t('cluster.grid.noCapacity') : null}</p> : null}
      {checks.length ? <p className="r9-muted">{t('cluster.grid.basisCheck', {
        list: checks.map((c) => `${c.name.split(',')[0]} ${fmt.pct(100 * c.ratio!, 0)}`).join(', ') })}</p> : null}
      {sets.map(([k, s]) => <p key={k} className="r9-src">{t(`cluster.grid.set.${k}`)}: {setLabel(s)} ({s.source})</p>)}
      <p className="r9-muted">{t('cluster.grid.proxy', { pct: fmt.pct(g.proxy.exchange_share_fy27_pct, 1) })} <span className="r9-src">({g.proxy.source})</span></p>
      <p className="r9-muted">{t('cluster.grid.unpricedNote')} {t('cluster.grid.losses')}</p>
      <p className="r9-sub"><b>{t('cluster.grid.notTitle')}</b></p>
      <ul className="r9-muted">
        {g.not_claimed.map((n) => <li key={n.code}>{t(`cluster.grid.not.${n.code}`, peak)} <span className="r9-src">({n.source})</span></li>)}
      </ul>
    </Card>
  )
}
