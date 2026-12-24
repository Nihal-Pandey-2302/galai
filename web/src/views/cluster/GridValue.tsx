import { HowWeKnow, KCard, ProvChip, shortName, Tiles, unitName, useI18n } from '../../shell'
import type { GridValue, PriceSet } from '../auditor/lib'
import { RangeTile } from './RangeTile'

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
  const crore = (v: number) => fmt.crore(v)
  const mw = (v: number) => fmt.mw(v)
  const peak = { mw: fmt.num(g.state_peak.mw), time: g.state_peak.time, date: g.state_peak.date }
  const order = [g.headline_set, ...sets.map(([k]) => k).filter((k) => k !== g.headline_set)]
  const rw = g.reserve_window_mw
  const checks = Object.entries(g.basis_check ?? {}).filter(([, c]) => c.ratio !== null)
  const aria = (label: string, lo: string, hi: string) => `${label}: ${t('common.range', { lo, hi })}`
  // a price set's label from its code: Rs per kWh figures (params *_rs_kwh) print as money; the English label otherwise
  const setLabel = (s: PriceSet) => (s.code && SET_CODES.has(s.code)
    ? t(`cluster.grid.setLabel.${s.code}`, Object.fromEntries(Object.entries(s.params ?? {}).map(([n, v]) =>
      (typeof v === 'number' ? [n.replace(/_rs_kwh$/, ''), fmt.rs(v, 2)] : [n, v]))))
    : s.label)
  const mwhLabel = t('cluster.grid.mwh', { hours: hours(g.evening_mwh_yr.start_h, g.evening_mwh_yr.end_h) })
  // the low unit can add load in the window (low < 0): then the tile says more or less than the usual day, never a minus
  const mixed = rw.low < 0
  const rwLabel = t(mixed ? 'cluster.grid.reserveMixed' : 'cluster.grid.reserve', { hours: hours(rw.start_h, rw.end_h) })
  const rwEnd = (v: number) => (!mixed ? mw(v) : v < 0 ? t('cluster.grid.mwMore', { v: mw(-v) }) : t('cluster.grid.mwLess', { v: mw(v) }))
  const rwAria = mixed ? `${rwLabel}: ${t('cluster.grid.reserveRangeMixed', { lo: mw(-rw.low), hi: mw(rw.high) })}`
    : aria(rwLabel, mw(rw.low), mw(rw.high))
  const share = rw.share_of_usual_pct
  const usualMw = fmt.range(rw.usual_low, rw.usual_high, (v) => fmt.mw(v))
  return (
    <KCard title={t('cluster.grid.title')} chips={<><ProvChip kind="model" /> <ProvChip kind="synthetic" /></>}>
      <p className="cl-sub">{t('cluster.grid.sub', { n: g.units.length })}</p>
      <Tiles>
        {order.map((k) => {
          const r = g.rs_cr_yr_by_price_set[k], label = t(`cluster.grid.rsSet.${k}`)
          return <RangeTile key={k} label={label} low={r.low} high={r.high} fmt={crore} aria={aria(label, crore(r.low), crore(r.high))} />
        })}
        <RangeTile label={mwhLabel} low={g.evening_mwh_yr.low} high={g.evening_mwh_yr.high} fmt={mwh}
          aria={aria(mwhLabel, mwh(g.evening_mwh_yr.low), mwh(g.evening_mwh_yr.high))} />
        <RangeTile label={rwLabel} low={rw.low} high={rw.high} fmt={rwEnd} aria={rwAria} />
      </Tiles>
      <ul className="cl-notes">
        {order.map((k, i) => <li key={k}><b>{t(`cluster.grid.rsSet.${k}`)}</b>: <span>{t(i === 0 ? 'cluster.grid.rsNote' : 'cluster.grid.rsAltNote')}</span></li>)}
        <li><b>{mwhLabel}</b>: <span>{t('cluster.grid.mwhNote')}</span></li>
        <li><b>{rwLabel}</b>: <span>{t('cluster.grid.reserveNote')}</span>{share ? <> <span>{share.low < 0
          ? t('cluster.grid.reserveShareMixed', { more: fmt.pct(-share.low, 0), less: fmt.pct(share.high, 0), usual: usualMw })
          : t('cluster.grid.reserveShare', { share: fmt.range(share.low, share.high, (v) => fmt.pct(v, 0)), usual: usualMw })}
          {' '}{rw.capacity_bound === null ? t('cluster.grid.noCapacity') : null}</span></> : null}</li>
      </ul>
      <div className="r9-scroll" tabIndex={0}>
        <table>
          <thead><tr><th>{t('cluster.grid.hours')}</th>
            {sets.map(([k]) => <th key={k} className="r">{t('cluster.grid.colSet', { set: t(`cluster.grid.set.${k}`) })}</th>)}</tr></thead>
          <tbody>
            {bands.map(([a, b]) => <tr key={a}><td>{hours(a, b)}</td>
              {sets.map(([k, s]) => { const p = price(s, a, b); return <td key={k} className="r">{p === null ? t('cluster.grid.unpriced') : fmt.num(p, 2)}</td> })}</tr>)}
            <tr><td><b>{t('cluster.grid.perYear')}</b></td>
              {sets.map(([k]) => <td key={k} className="r"><b>{fmt.range(g.rs_cr_yr_by_price_set[k].low, g.rs_cr_yr_by_price_set[k].high, crore)}</b></td>)}</tr>
          </tbody>
        </table>
      </div>
      {checks.length ? <p className="cl-muted">{t('cluster.grid.basisCheck', {
        list: checks.map(([key, c]) => `${shortName(unitName(t, key, c.name))} ${fmt.pct(100 * c.ratio!, 0)}`).join(', ') })}</p> : null}
      <HowWeKnow summary={t('cluster.grid.notTitle')}>
        <ul>{g.not_claimed.map((n) => <li key={n.code}>{t(`cluster.grid.not.${n.code}`, peak)} <span className="r9-src">({n.source})</span></li>)}</ul>
      </HowWeKnow>
      <HowWeKnow summary={t('auditor.sourcesTitle')}>
        {sets.map(([k, s]) => <p key={k} className="r9-src">{t(`cluster.grid.set.${k}`)}: {setLabel(s)} ({s.source})</p>)}
        <p>{t('cluster.grid.proxy', { pct: fmt.pct(g.proxy.exchange_share_fy27_pct, 1) })} <span className="r9-src">({g.proxy.source})</span></p>
        <p>{t('cluster.grid.unpricedNote')} {t('cluster.grid.losses')}</p>
      </HowWeKnow>
    </KCard>
  )
}
