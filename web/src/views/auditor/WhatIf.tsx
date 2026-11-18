import type { MouseEvent } from 'react'
import { Card, ErrorBox, Loading, Marker, Page, unitName, useApi, useI18n, useLoad, useUnit, type ViewProps } from '../../shell'
import { SweepLine, TableView } from './charts'
import { signed, tariffKey, yrs } from './lib'
import './row9.css'

type Row = { code: string; cost_t_vs_B2_pct: number; net_saving_lakh_vs_B2: number; billing_demand_kva: number; peak_kva: number; breaks_rules: string[] }
type UP = { kw_per_t: number; feasible: boolean; util_pct: number; heats: number; I1_cost_pct: number; I2_cost_pct: number; R1_cost_pct: number; I1_net_lakh: number; I2_net_lakh: number }
type Sens = { case: string; feasible: boolean; I1_cost_pct: number; I2_cost_pct: number; I3_cost_pct: number; I1_net_lakh: number; I3_payback_yr: number | null; I3_kwh_pct: number }
type Results = Record<string, unknown> & {
  tariffs: Record<string, { id: string; name: string }>
  shop: { melt_utilisation_pct: number }
  utilisation_power: UP[]
  sensitivity: Sens[]
  definitions: Record<string, string>
}

/** What-if for the auditor: the naive rule next to Galai, savings against spare melt
 *  capacity, and the sensitivity sweep. All on the archetype (results.json), labelled so. */
export function WhatIfView({ params, navigate }: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const unit = useUnit(params.unit)
  const res = useLoad(() => api.results() as Promise<unknown> as Promise<Results>, [api])
  if (res.error) return <ErrorBox error={res.error} onRetry={res.reload} />
  if (res.loading || unit.loading) return <Loading />
  const r = res.data!
  const u = unit.data
  const key = u ? tariffKey(r, u.tariff_id) : 'msedcl'
  const rows = key ? (r[key] as Row[]) : undefined
  const by = Object.fromEntries((rows ?? []).map((x) => [x.code, x]))
  const sweep = r.utilisation_power.filter((x) => x.feasible).sort((a, b) => a.util_pct - b.util_pct)
  const go = (p: string) => (e: MouseEvent) => { e.preventDefault(); navigate(p) }
  return (
    <Page title={t('auditor.whatifTitle')} sub={<>{t('auditor.archetypeNote')} <Marker kind="model" /></>}>
      <div className="r9">
        {u && <nav className="r9-links"><a href={`#/u/${params.unit}/workbench`} onClick={go(`/u/${params.unit}/workbench`)}>{t('auditor.backWorkbench', { unit: unitName(t, u.fleet_key, u.name) })}</a></nav>}

        {by.R1 && by.I1 && (
          <Card title={t('auditor.naiveTitle')}>
            <p className="r9-sub">{t('auditor.naiveSub', { tariff: r.tariffs[key!].name })}</p>
            {/* the obvious rule and Galai's plan as two bars on one scale; the words under each are the tiles' own */}
            <ul className="r9-vs">
              {([['R1', 'auditor.naiveRule'], ['I1', 'auditor.galaiPlan']] as const).map(([code, label]) => {
                const x = by[code]
                const top = Math.max(Math.abs(by.R1.net_saving_lakh_vs_B2), Math.abs(by.I1.net_saving_lakh_vs_B2), 0)
                return (
                  <li key={code} className={code === 'I1' ? 'r9-vs-galai' : undefined}>
                    <div className="k">{t(label)}</div>
                    <div className="r9-vs-row">
                      <span className="r9-vs-track" aria-hidden="true"><i className={x.net_saving_lakh_vs_B2 < 0 ? 'r9-neg' : undefined}
                        style={{ width: `${top > 0 ? (Math.abs(x.net_saving_lakh_vs_B2) / top) * 100 : 0}%` }} /></span>
                      <span className="v">{fmt.lakh(x.net_saving_lakh_vs_B2)}<span className="r9-muted"> {t('auditor.perYear')}</span></span>
                    </div>
                    <div className="s">{t('auditor.energyCut', { pct: fmt.pct(x.cost_t_vs_B2_pct) })}</div>
                    <div className="s">{t('auditor.billedDemand', { kva: fmt.num(x.billing_demand_kva), base: fmt.num(by.B2.billing_demand_kva) })}</div>
                    {code === 'R1'
                      ? x.breaks_rules.length > 0 && <div className="s"><span className="r9-tag warn">{t('auditor.breaksMoulds')}</span></div>
                      : <div className="s">{t('auditor.keepsRules')}</div>}
                  </li>
                )
              })}
            </ul>
          </Card>
        )}

        <Card title={t('auditor.utilTitle')}>
          <p className="r9-sub">{t('auditor.utilSub')}</p>
          <SweepLine
            points={sweep.map((x) => ({ x: x.util_pct, y: x.I1_cost_pct,
              tip: t('auditor.utilTip', { util: fmt.pct(x.util_pct, 0), kw: fmt.num(x.kw_per_t), i1: fmt.pct(x.I1_cost_pct), i2: fmt.pct(x.I2_cost_pct), lakh: fmt.lakh(x.I1_net_lakh) }) }))}
            xLabel={t('auditor.utilX')} yLabel={t('auditor.utilY')}
            fmtX={(v) => fmt.pct(v, 0)} fmtY={(v) => signed(v, (x) => fmt.pct(x, 0))} marker={r.shop.melt_utilisation_pct} />
          <p className="r9-muted">{t('auditor.utilMarker', { util: fmt.pct(r.shop.melt_utilisation_pct, 0) })}</p>
          <TableView label={t('auditor.table')}
            head={[t('auditor.utilX'), 'kW/t', t('auditor.colI1'), t('auditor.colI2'), t('auditor.colR1'), t('auditor.colNet')]}
            rows={sweep.map((x) => [fmt.pct(x.util_pct, 0), fmt.num(x.kw_per_t), signed(x.I1_cost_pct, fmt.pct), signed(x.I2_cost_pct, fmt.pct), signed(x.R1_cost_pct, fmt.pct), signed(x.I1_net_lakh, fmt.lakh)])} />
          <p className="r9-src">{r.definitions.utilisation_power}</p>
        </Card>

        <Card title={t('auditor.sensTitle')}>
          <p className="r9-sub">{t('auditor.sensSub')}</p>
          <div className="r9-scroll r9-sens" tabIndex={0}>
            <table>
              <thead><tr><th>{t('auditor.colCase')}</th><th className="r">{t('auditor.colI1')}</th><th className="r">{t('auditor.colI2')}</th>
                <th className="r">{t('auditor.colI3')}</th><th className="r">{t('auditor.colI3kwh')}</th><th className="r">{t('auditor.colPayback')}</th></tr></thead>
              <tbody>{r.sensitivity.map((x) => (
                <tr key={x.case}>
                  <td>{x.case}</td>
                  {x.feasible ? <>
                    <td className="r">{signed(x.I1_cost_pct, fmt.pct)}</td><td className="r">{signed(x.I2_cost_pct, fmt.pct)}</td><td className="r">{signed(x.I3_cost_pct, fmt.pct)}</td>
                    <td className="r">{fmt.pct(x.I3_kwh_pct)}</td><td className="r">{t('auditor.yrs', { v: yrs(fmt.num, x.I3_payback_yr) })}</td>
                  </> : <td className="r9-infeasible" colSpan={5}>{t('auditor.infeasible')}</td>}
                </tr>
              ))}</tbody>
            </table>
          </div>
        </Card>
      </div>
    </Page>
  )
}
