import { useEffect } from 'react'
import { R, fmt, pretty, scenario, todMoney, type TariffKey } from './data'
import { useI18n } from './i18n'

/** Benchmark, free-money flags, ranked retrofits and the pre-DPR export. */
export function Auditor({ tariff }: { tariff: TariffKey }) {
  const { t } = useI18n()
  const usual = scenario(tariff, 'B2')
  const sched = scenario(tariff, 'I2')
  const pkg = scenario(tariff, 'I3')
  const s = R.shop
  const b = R.benchmark
  const meltKwhT = (s.heats * s.heat_kwh + usual.cold_starts * s.cold_start_kwh) / s.good_t_day
  const kwhPerKg = s.heat_kwh / 1000
  const demandPct = (100 * usual.peak_kva) / s.contract_demand_kva
  const surchargeMonth = todMoney(tariff, usual).surcharge

  const metrics = [
    { label: t('auditor', 'secTotal'), val: fmt.n(usual.kwh_t), norm: `${fmt.n(b.sec_total_cluster_kwh_t[0])}–${fmt.n(b.sec_total_cluster_kwh_t[1])}`, ok: usual.kwh_t <= b.sec_total_cluster_kwh_t[1] },
    { label: t('auditor', 'secMelt'), val: fmt.n(meltKwhT), norm: `${b.sec_melt_cluster_kwh_t[0]}–${b.sec_melt_cluster_kwh_t[1]}`, ok: meltKwhT <= b.sec_melt_cluster_kwh_t[1] },
    { label: t('auditor', 'furnace'), val: kwhPerKg.toFixed(2), norm: `IGBT ${b.furnace_kwh_kg.igbt.toFixed(2)}`, ok: kwhPerKg <= b.furnace_kwh_kg.igbt },
    { label: t('auditor', 'demand'), val: `${fmt.n(usual.peak_kva)} / ${fmt.n(s.contract_demand_kva)}`, norm: '≥ 75%', ok: demandPct >= 75 },
    { label: t('auditor', 'pf'), val: s.pf.toFixed(2), norm: '≥ 0.90', ok: s.pf >= 0.9 },
  ]

  const ecms = R.ecm_ranking
  const yr = (v: number | null) => (v == null ? '–' : t('auditor', 'years', { v: v.toFixed(2) }))

  // ?dpr=1 opens straight into the print layout (used to render the sample PDF)
  useEffect(() => {
    if (new URLSearchParams(location.search).has('dpr')) document.body.classList.add('print-dpr')
  }, [])

  const exportDpr = () => {
    document.body.classList.add('print-dpr')
    const done = () => {
      document.body.classList.remove('print-dpr')
      window.removeEventListener('afterprint', done)
    }
    window.addEventListener('afterprint', done)
    window.print()
  }

  const ecmTable = (
    <table>
      <thead>
        <tr>
          <th>{t('auditor', 'colMeasure')}</th>
          <th className="r">{t('auditor', 'colCapex')}</th>
          <th className="r">{t('auditor', 'colSaving')}</th>
          <th className="r">{t('auditor', 'colPayback')}</th>
          <th className="r">{t('auditor', 'colKwh')}</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>{t('auditor', 'schedRow')}</td>
          <td className="r">₹0</td>
          <td className="r">{fmt.lakh(sched.net_saving_lakh_vs_B2)}</td>
          <td className="r">–</td>
          <td className="r">−{fmt.pct(sched.kwh_t_vs_B2_pct)}</td>
        </tr>
        {ecms.map((e) => (
          <tr key={e.name}>
            <td>{pretty(e.name)}</td>
            <td className="r">{fmt.capex(e.capex_lakh)}</td>
            <td className="r">{fmt.lakh(e.saving_lakh_yr)}</td>
            <td className="r">{yr(e.payback_yr)}</td>
            <td className="r">−{fmt.pct(e.kwh_t_saving_pct)}</td>
          </tr>
        ))}
        <tr className="hl">
          <td><b>{t('auditor', 'package')}</b></td>
          <td className="r"><b>{fmt.capex(pkg.ecm_capex_lakh)}</b></td>
          <td className="r"><b>{fmt.lakh(pkg.net_saving_lakh_vs_B2)}</b></td>
          <td className="r"><b>{yr(pkg.payback_yr)}</b></td>
          <td className="r"><b>−{fmt.pct(pkg.kwh_t_vs_B2_pct)}</b></td>
        </tr>
      </tbody>
    </table>
  )

  return (
    <>
      <div className="stack">
        <div className="card">
          <div className="head">
            <div>
              <h1>{t('auditor', 'title')}</h1>
              <div className="muted small">{t('app', 'unit', { city: t('app', tariff === 'tnerc' ? 'tnercCity' : 'msedclCity') })} · {R.tariffs[tariff].name}</div>
            </div>
            <div className="no-print" style={{ textAlign: 'right' }}>
              <button className="btn primary" onClick={exportDpr}>{t('auditor', 'export')}</button>
              <div className="tiny" style={{ marginTop: 4, maxWidth: 280 }}>{t('auditor', 'exportNote')}</div>
            </div>
          </div>
          <h3 style={{ marginBottom: 6 }}>{t('auditor', 'profile')}</h3>
          <div className="tbl-wrap">
            <table>
              <thead><tr><th>{t('auditor', 'metric')}</th><th className="r">{t('auditor', 'unitVal')}</th><th className="r">{t('auditor', 'cluster')}</th><th>{t('auditor', 'status')}</th></tr></thead>
              <tbody>
                {metrics.map((m) => (
                  <tr key={m.label}>
                    <td>{m.label}</td>
                    <td className="r"><b>{m.val}</b></td>
                    <td className="r muted">{m.norm}</td>
                    <td><span className={`pill ${m.ok ? 'ok' : 'warn'}`}>{m.ok ? '✓ ' + t('auditor', 'ok') : '! ' + t('auditor', 'check')}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note">{t('app', 'source')}: {b.src}</p>
        </div>

        <div className="card">
          <h3 style={{ marginBottom: 8 }}>{t('auditor', 'flagsTitle')}</h3>
          <ul className="rules">
            <li>{t('auditor', 'flagTod', { v: fmt.rs(surchargeMonth) })}</li>
            <li>{t('auditor', 'flagDemand', { b: fmt.n(usual.billing_demand_kva), p: fmt.n(demandPct) })}</li>
          </ul>
        </div>

        <div className="card">
          <h3 style={{ marginBottom: 8 }}>{t('auditor', 'ecmTitle')}</h3>
          <div className="tbl-wrap">{ecmTable}</div>
          <p className="note">{t('auditor', 'ecmNote')} {t('app', 'source')}: UNIDO/BEE Coimbatore foundry technology compendium.</p>
        </div>
      </div>

      {/* print-only: the pre-DPR draft */}
      <div className="dpr">
        <h1>{t('dpr', 'title')}</h1>
        <p className="muted">{t('dpr', 'sub')}</p>
        <p><b>{t('dpr', 'draft')}</b></p>

        <h2 style={{ marginTop: 18 }}>{t('dpr', 's1')}</h2>
        <p>{t('app', 'unit', { city: t('app', tariff === 'tnerc' ? 'tnercCity' : 'msedclCity') })}. {R.tariffs[tariff].name}. Contract demand {fmt.n(s.contract_demand_kva)} kVA, PF {s.pf}, {s.operating_days} operating days.</p>

        <h2 style={{ marginTop: 18 }}>{t('dpr', 's2')}</h2>
        <table>
          <tbody>
            <tr><td>Energy cost per tonne</td><td className="r">{fmt.rs(usual.cost_t)}</td></tr>
            <tr><td>Specific energy</td><td className="r">{fmt.n(usual.kwh_t)} kWh/t</td></tr>
            <tr><td>Annual electricity bill (energy + demand)</td><td className="r">{fmt.lakh(usual.annual_cost_lakh)}</td></tr>
            <tr><td>Annual consumption</td><td className="r">{fmt.n(usual.annual_mwh)} MWh</td></tr>
            <tr><td>{t('dpr', 'annualCo2', { v: R.grid_co2.version, f: R.grid_co2.weighted_avg_tco2_mwh.toFixed(3) })}</td><td className="r">{fmt.n(usual.annual_tco2_flat)} tCO₂</td></tr>
          </tbody>
        </table>

        <h2 style={{ marginTop: 18 }}>{t('dpr', 's3')}</h2>
        {ecmTable}

        <h2 style={{ marginTop: 18 }}>{t('dpr', 's4')}</h2>
        <table>
          <tbody>
            <tr><td>Total capex</td><td className="r">{fmt.capex(pkg.ecm_capex_lakh)}</td></tr>
            <tr><td>Net annual saving (after shift allowance)</td><td className="r">{fmt.lakh(pkg.net_saving_lakh_vs_B2)}</td></tr>
            <tr><td>Simple payback on retrofit capex</td><td className="r">{yr(pkg.payback_yr)}</td></tr>
            <tr><td>Energy cost per tonne</td><td className="r">{fmt.rs(usual.cost_t)} → {fmt.rs(pkg.cost_t)} (−{fmt.pct(pkg.cost_t_vs_B2_pct)})</td></tr>
            <tr><td>Specific energy</td><td className="r">−{fmt.pct(pkg.kwh_t_vs_B2_pct)}</td></tr>
            <tr><td>CO₂ per tonne (CEA flat factor)</td><td className="r">−{fmt.pct(pkg.co2_flat_t_vs_B2_pct)}</td></tr>
          </tbody>
        </table>

        <h2 style={{ marginTop: 18 }}>{t('dpr', 's5')}</h2>
        <p>{t('dpr', 'mv')}</p>

        <h2 style={{ marginTop: 18 }}>{t('dpr', 's6')}</h2>
        <ul className="small">
          {Object.values(R.sources).map((src) => <li key={src}>{src}</li>)}
        </ul>
      </div>
    </>
  )
}
