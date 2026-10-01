import { R, fmt, type Code, type TariffKey } from '../data'
import { useI18n } from '../i18n'
import { useTip } from '../components/Tip'

const ORDER: Code[] = ['B1', 'R1', 'I1', 'I2', 'I2c', 'I3']
const colorOf = (c: Code) => (c === 'B1' ? 'var(--base)' : c === 'R1' ? 'var(--ink-3)' : 'var(--galai)')

function ScenarioBars({ tariff }: { tariff: TariffKey }) {
  const { t } = useI18n()
  const tip = useTip()
  const rows = ORDER.map((c) => R[tariff].find((s) => s.code === c)!)
  const W = 1040, L = 230, RW = W - L - 150, BH = 22, GAP = 12
  const max = 25
  const x = (v: number) => L + (Math.max(v, 0) / max) * RW
  const H = rows.length * (BH + GAP) + 24
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} style={{ maxWidth: W }} role="img" aria-label={t('whatif', 'scenarios')}>
        {[0, 5, 10, 15, 20, 25].map((v) => (
          <g key={v}>
            <line className="grid" x1={x(v)} x2={x(v)} y1={0} y2={H - 20} />
            <text x={x(v)} y={H - 6} textAnchor="middle">{v}%</text>
          </g>
        ))}
        {rows.map((s, i) => {
          const y = i * (BH + GAP)
          const body = <><b>{t('code', s.code)}</b><br />{fmt.rs(s.cost_t)}/t · −{fmt.pct(s.cost_t_vs_B2_pct)}<br />{fmt.lakh(s.net_saving_lakh_vs_B2)}/yr</>
          return (
            <g key={s.code} onMouseMove={(e) => tip.show(e, body)} onMouseLeave={tip.hide}>
              <text x={L - 10} y={y + 15} textAnchor="end" style={{ fontSize: 12, fill: 'var(--ink)' }}>{t('code', s.code)}</text>
              <rect x={L} y={y} width={Math.max(x(s.cost_t_vs_B2_pct) - L, 2)} height={BH} rx={4} fill={colorOf(s.code)} />
              <text x={x(s.cost_t_vs_B2_pct) + 8} y={y + 15} style={{ fontSize: 12, fill: 'var(--ink)', fontWeight: 600 }}>
                {fmt.pct(s.cost_t_vs_B2_pct)} · {fmt.lakh(s.net_saving_lakh_vs_B2)}
              </text>
            </g>
          )
        })}
      </svg>
      <div className="legend">
        <span><i className="swatch" style={{ background: 'var(--galai)' }} />{t('whatif', 'sched')}</span>
        <span><i className="swatch" style={{ background: 'var(--base)' }} />{t('code', 'B1')}</span>
        <span><i className="swatch" style={{ background: 'var(--ink-3)' }} />{t('whatif', 'rule')}</span>
      </div>
      {tip.node}
    </div>
  )
}

function Tornado() {
  const { t } = useI18n()
  const tip = useTip()
  const base = R.sensitivity[0].I1_cost_pct as number
  const rows = R.sensitivity.slice(1)
    .map((s) => ({ label: s.case as string, v: s.I1_cost_pct as number }))
    .filter((r) => Math.abs(r.v - base) > 0.05)
    .sort((a, b) => Math.abs(b.v - base) - Math.abs(a.v - base))
  const flat = R.sensitivity.slice(1).filter((s) => Math.abs((s.I1_cost_pct as number) - base) <= 0.05).map((s) => s.case as string)
  const W = 1040, L = 340, RW = W - L - 60, BH = 18, GAP = 8
  const lo = 0, hi = 16
  const x = (v: number) => L + ((v - lo) / (hi - lo)) * RW
  const H = rows.length * (BH + GAP) + 24
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} style={{ maxWidth: W }} role="img" aria-label={t('whatif', 'sens')}>
        {[0, 4, 8, 12, 16].map((v) => (
          <g key={v}>
            <line className="grid" x1={x(v)} x2={x(v)} y1={0} y2={H - 20} />
            <text x={x(v)} y={H - 6} textAnchor="middle">{v}%</text>
          </g>
        ))}
        <line x1={x(base)} x2={x(base)} y1={0} y2={H - 20} stroke="var(--ink)" strokeWidth={1.5} strokeDasharray="3 3" />
        {rows.map((r, i) => {
          const y = i * (BH + GAP)
          const a = Math.min(x(r.v), x(base)), w = Math.abs(x(r.v) - x(base))
          const body = <><b>{r.label}</b><br />{fmt.pct(r.v)} ({t('whatif', 'base')} {fmt.pct(base)})</>
          return (
            <g key={r.label} onMouseMove={(e) => tip.show(e, body)} onMouseLeave={tip.hide}>
              <text x={L - 10} y={y + 13} textAnchor="end" style={{ fontSize: 12, fill: 'var(--ink)' }}>{r.label.length > 52 ? r.label.slice(0, 51) + '…' : r.label}</text>
              <rect x={a} y={y} width={Math.max(w, 2)} height={BH} rx={3} fill={r.v > base ? 'var(--galai)' : 'var(--ink-3)'} />
              <text x={r.v > base ? x(r.v) + 6 : x(r.v) - 6} y={y + 13} textAnchor={r.v > base ? 'start' : 'end'} style={{ fontSize: 12 }}>{fmt.pct(r.v)}</text>
            </g>
          )
        })}
      </svg>
      <p className="note">
        {t('whatif', 'base')}: {fmt.pct(base)} (MSEDCL). Unchanged: {flat.join('; ')}.
      </p>
      {tip.node}
    </div>
  )
}

function Utilisation() {
  const { t } = useI18n()
  const tip = useTip()
  const pts = R.utilisation.filter((u) => u.feasible)
  const W = 1040, L = 48, B = 40, PW = W - L - 40, H = 300, PH = H - B - 10
  const x = (u: number) => L + (u / 65) * PW
  const y = (v: number) => 10 + PH - (Math.max(v, 0) / 16) * PH
  const path = (k: 'I1_cost_pct' | 'R1_cost_pct') => pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.util_pct)},${y(p[k])}`).join(' ')
  const first = pts[0]
  const baseUtil = (R.shop.heats * R.shop.cycle_slots * 100) / (R.shop.n_furnaces * 64)
  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} style={{ maxWidth: W }} role="img" aria-label={t('whatif', 'util')}>
        {[0, 4, 8, 12, 16].map((v) => (
          <g key={v}><line className="grid" x1={L} x2={L + PW} y1={y(v)} y2={y(v)} /><text x={L - 6} y={y(v) + 4} textAnchor="end">{v}%</text></g>
        ))}
        {[10, 20, 30, 40, 50, 60].map((u) => <text key={u} x={x(u)} y={H - B + 18} textAnchor="middle">{u}%</text>)}
        <text x={L + PW / 2} y={H - 4} textAnchor="middle">{t('whatif', 'utilAxis')}</text>
        <line x1={x(baseUtil)} x2={x(baseUtil)} y1={10} y2={10 + PH} stroke="var(--ink-3)" strokeDasharray="3 3" />
        <text x={x(baseUtil) + 4} y={20} style={{ fontSize: 10 }}>{t('whatif', 'base')}</text>
        <path d={path('R1_cost_pct')} fill="none" stroke="var(--ink-3)" strokeWidth={2} strokeDasharray="5 4" />
        <path d={path('I1_cost_pct')} fill="none" stroke="var(--galai)" strokeWidth={2} />
        {pts.map((p) => (
          <g key={p.tpa}>
            <circle cx={x(p.util_pct)} cy={y(p.I1_cost_pct)} r={4} fill="var(--galai)" stroke="var(--surface)" strokeWidth={2} />
            <circle cx={x(p.util_pct)} cy={y(p.I1_cost_pct)} r={12} fill="transparent"
              onMouseMove={(e) => tip.show(e, <><b>{fmt.n(p.tpa)} t/yr</b> · {fmt.one(p.util_pct)}%<br />{t('whatif', 'sched')}: {fmt.pct(p.I1_cost_pct)}<br />{t('whatif', 'rule')}: {fmt.pct(p.R1_cost_pct)}</>)}
              onMouseLeave={tip.hide} />
          </g>
        ))}
        <text x={x(first.util_pct) - 8} y={y(first.I1_cost_pct) + 4} textAnchor="end" style={{ fontSize: 12, fill: 'var(--ink)', fontWeight: 600 }}>{t('whatif', 'sched')}</text>
        <text x={x(first.util_pct) - 8} y={y(first.R1_cost_pct) + 4} textAnchor="end" style={{ fontSize: 12 }}>{t('whatif', 'rule')}</text>
      </svg>
      <div className="legend">
        <span><i className="swatch" style={{ background: 'var(--galai)' }} />{t('whatif', 'sched')}</span>
        <span><i className="swatch" style={{ background: 'var(--ink-3)' }} />{t('whatif', 'rule')}</span>
      </div>
      {tip.node}
    </div>
  )
}

export function WhatIf({ tariff }: { tariff: TariffKey }) {
  const { t } = useI18n()
  const lc = R.legacy_check
  return (
    <div className="stack">
      <div className="card">
        <h2 style={{ marginBottom: 4 }}>{t('whatif', 'scenarios')}</h2>
        <div className="tiny" style={{ marginBottom: 12 }}>{R.tariffs[tariff].name} · B2 = {fmt.rs(R[tariff].find((s) => s.code === 'B2')!.cost_t)}/t</div>
        <ScenarioBars tariff={tariff} />
        <details className="small" style={{ marginTop: 10 }}>
          <summary>{t('whatif', 'table')}</summary>
          <div className="tbl-wrap">
            <table>
              <thead><tr><th>Scenario</th><th className="r">₹/t</th><th className="r">cost</th><th className="r">kWh/t</th><th className="r">CO₂/t (flat)</th><th className="r">net ₹ L/yr</th></tr></thead>
              <tbody>
                {R[tariff].map((s) => (
                  <tr key={s.code}><td>{t('code', s.code)}</td><td className="r">{fmt.n(s.cost_t)}</td><td className="r">−{fmt.pct(s.cost_t_vs_B2_pct)}</td><td className="r">−{fmt.pct(s.kwh_t_vs_B2_pct)}</td><td className="r">−{fmt.pct(s.co2_flat_t_vs_B2_pct)}</td><td className="r">{fmt.one(s.net_saving_lakh_vs_B2)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </div>

      {tariff === 'msedcl' && (
        <div className="card">
          <h2 style={{ marginBottom: 12 }}>{t('whatif', 'legacy')}</h2>
          <div className="stats">
            <div className="stat"><div className="label">{t('whatif', 'night')} · {t('whatif', 'old')}</div><div className="value">{fmt.rs(lc.B1_old_cost_t)}/t</div></div>
            <div className="stat"><div className="label">{t('whatif', 'day')} · {t('whatif', 'old')}</div><div className="value">{fmt.rs(lc.B2_old_cost_t)}/t</div></div>
            <div className="stat"><div className="label">{t('whatif', 'night')} · {t('whatif', 'new')}</div><div className="value">{fmt.rs(lc.B1_new_cost_t)}/t</div></div>
            <div className="stat base"><div className="label">{t('whatif', 'day')} · {t('whatif', 'new')} (B2)</div><div className="value">{fmt.rs(lc.B2_new_cost_t)}/t</div></div>
          </div>
          <p className="note">{t('app', 'source')}: MERC MYT order, March 2025; MSEDCL legacy ToD (Case 322 of 2019); Galai simulator.</p>
        </div>
      )}

      <div className="card">
        <h2 style={{ marginBottom: 12 }}>{t('whatif', 'sens')}</h2>
        <Tornado />
      </div>
      <div className="card">
        <h2 style={{ marginBottom: 12 }}>{t('whatif', 'util')}</h2>
        <Utilisation />
      </div>
    </div>
  )
}
