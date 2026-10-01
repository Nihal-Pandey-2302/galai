import { R, fmt, scenario, slotTime, todMoney, type TariffKey } from '../data'
import { useI18n } from '../i18n'

/** The owner's one-number-a-month card, sized for a phone. */
export function Owner({ tariff }: { tariff: TariffKey }) {
  const { t } = useI18n()
  const now = scenario(tariff, 'I1')       // following the daily plan, shifts unchanged
  const usual = scenario(tariff, 'B2')
  const next = scenario(tariff, 'I2')      // the one shift change worth making
  const months = 12
  const savedMonth = (now.net_saving_lakh_vs_B2 * 1e5) / months
  const extraMonth = ((next.net_saving_lakh_vs_B2 - now.net_saving_lakh_vs_B2) * 1e5) / months
  const tod = todMoney(tariff, now)
  const todUsual = todMoney(tariff, usual)
  const [lo, hi] = R.benchmark.sec_total_cluster_kwh_t
  const scaleLo = 900
  const scaleHi = 1300
  const pos = (v: number) => `${((v - scaleLo) / (scaleHi - scaleLo)) * 100}%`
  const inNorm = now.kwh_t <= hi

  return (
    <div className="card phone">
      <h3>{t('owner', 'title')}</h3>
      <div className="tiny" style={{ marginTop: 2 }}>{t('owner', 'month', { d: R.shop.operating_days / months })}</div>

      <div style={{ marginTop: 18 }} className="muted small">{t('owner', 'perTonne')}</div>
      <div className="hero">{fmt.rs(now.cost_t)}</div>
      <div className="small">
        <span className="muted">{t('owner', 'before')}: </span>
        <span className="num" style={{ color: 'var(--base)', fontWeight: 600 }}>{fmt.rs(usual.cost_t)}</span>
        <span className="muted"> · −{fmt.pct(now.cost_t_vs_B2_pct)}</span>
      </div>

      <div style={{ marginTop: 16 }}>
        <div className="vs"><span>{t('owner', 'saved')}<br /><span className="tiny">{t('owner', 'savedNote')}</span></span><b className="num" style={{ color: 'var(--galai)' }}>{fmt.rs(savedMonth)}</b></div>
        <div className="vs"><span>{t('owner', 'surcharge')}</span><span className="num" style={{ textAlign: 'right' }}><b>{fmt.rs(tod.surcharge)}</b><br /><span className="tiny">{t('owner', 'before')}: {fmt.rs(todUsual.surcharge)}</span></span></div>
        <div className="vs"><span>{t('owner', 'rebate')}</span><span className="num" style={{ textAlign: 'right' }}><b>{fmt.rs(tod.rebate)}</b><br /><span className="tiny">{t('owner', 'before')}: {fmt.rs(todUsual.rebate)}</span></span></div>
      </div>

      <div style={{ marginTop: 16 }}>
        <div className="small muted">{t('owner', 'sec')}</div>
        <div><b className="num">{fmt.n(now.kwh_t)} kWh/t</b> <span className={`pill ${inNorm ? 'ok' : 'warn'}`}>{inNorm ? t('owner', 'inNorm') : t('owner', 'aboveNorm')}</span></div>
        <div className="meter" role="img" aria-label={t('owner', 'norm', { lo: fmt.n(lo), hi: fmt.n(hi) })}>
          <div className="band" style={{ left: pos(lo), width: `calc(${pos(hi)} - ${pos(lo)})` }} />
          <div className="mark" style={{ left: pos(now.kwh_t) }} />
        </div>
        <div className="tiny">{t('owner', 'norm', { lo: fmt.n(lo), hi: fmt.n(hi) })}</div>
      </div>

      <div className="action">
        <div className="small" style={{ fontWeight: 700, marginBottom: 4 }}>{t('owner', 'actionTitle')}</div>
        <div className="small">
          {extraMonth > 0
            ? t('owner', 'action', { t: slotTime(next.window[0][0]), v: fmt.rs(extraMonth) })
            : t('owner', 'actionNone')}
        </div>
      </div>
      <p className="note">{t('app', 'modelNote')}</p>
    </div>
  )
}
