import { useState } from 'react'
import { Timeline } from '../components/Timeline'
import { R, fmt, heats, scenario, slotTime, type Code, type TariffKey } from '../data'
import { useI18n } from '../i18n'

const PLANS: Code[] = ['I1', 'I2', 'I2c', 'I3']
// Latin digits everywhere so the date matches every other number on the sheet
const LOCALE = { en: 'en-IN', hi: 'hi-IN-u-nu-latn', mr: 'mr-IN-u-nu-latn' } as const

export function Plan({ tariff }: { tariff: TariffKey }) {
  const { t, lang } = useI18n()
  const [code, setCode] = useState<Code>('I1')
  const [today] = useState(() => new Date())
  const plan = scenario(tariff, code)
  const usual = scenario(tariff, 'B2')
  const hs = heats(tariff, plan)
  const usualHs = heats(tariff, usual)
  const date = new Intl.DateTimeFormat(LOCALE[lang], { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(today)
  const peakCount = (h: typeof hs) => h.filter((x) => x.band === 'peak').length

  return (
    <div className="stack sheet">
      <div className="card">
        <div className="head">
          <div>
            <h1>{t('plan', 'title')}</h1>
            <div className="muted small">{t('plan', 'for', { date })} · {t('app', 'unit', { city: t('app', tariff === 'tnerc' ? 'tnercCity' : 'msedclCity') })}</div>
          </div>
          <div className="controls no-print">
            <label className="small muted" htmlFor="plan-sel">{t('plan', 'scenario')}</label>
            <select id="plan-sel" value={code} onChange={(e) => setCode(e.target.value as Code)}>
              {PLANS.map((c) => <option key={c} value={c}>{t('code', c)}</option>)}
            </select>
            <button className="btn" onClick={() => window.print()}>{t('app', 'print')}</button>
          </div>
        </div>

        <div className="stats" style={{ marginBottom: 18 }}>
          <div className="stat"><div className="label">{t('plan', 'heats')}</div><div className="value">{hs.length}</div><div className="sub">2 × 1 t</div></div>
          <div className="stat"><div className="label">{t('plan', 'firstOn')}</div><div className="value">{slotTime(hs[0].start)}</div></div>
          <div className="stat"><div className="label">{t('plan', 'lastTap')}</div><div className="value">{slotTime(hs[hs.length - 1].tap)}</div></div>
          <div className="stat galai">
            <div className="label">{t('plan', 'inPeak')}</div>
            <div className="value">{peakCount(hs)}</div>
            <div className="sub">{t('plan', 'usual')}: {peakCount(usualHs)}</div>
          </div>
          <div className="stat galai">
            <div className="label">{t('plan', 'costToday')}</div>
            <div className="value">{fmt.rs(plan.cost)}</div>
            <div className="sub">{t('plan', 'vsUsual', { v: fmt.rs(usual.cost - plan.cost) })}</div>
          </div>
        </div>

        <Timeline tariff={tariff} plan={plan} usual={usual} />
      </div>

      <div className="card">
        <div className="tbl-wrap">
          <table>
            <thead>
              <tr>
                <th>{t('plan', 'colN')}</th>
                <th>{t('plan', 'colFurnace')}</th>
                <th>{t('plan', 'colOn')}</th>
                <th>{t('plan', 'colTap')}</th>
                <th>{t('plan', 'colMould')}</th>
                <th>{t('plan', 'colBand')}</th>
                <th>{t('plan', 'colNote')}</th>
              </tr>
            </thead>
            <tbody>
              {hs.map((h) => (
                <tr key={h.n}>
                  <td className="num"><b>{h.n}</b></td>
                  <td>{h.furnace === 0 ? 'A' : 'B'}</td>
                  <td className="num"><b>{slotTime(h.start)}</b></td>
                  <td className="num">{slotTime(h.tap)}</td>
                  <td>{t('plan', 'mould', { n: h.n })}</td>
                  <td><span className={`pill ${h.band}`}>{t('band', h.band)}</span></td>
                  <td className="small">{h.cold ? t('plan', 'cold') : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h3 style={{ marginBottom: 8 }}>{t('plan', 'rulesTitle')}</h3>
        <ol className="rules">
          <li>{t('plan', 'rule1', { kva: fmt.n(R.shop.contract_demand_kva) })}</li>
          <li>{t('plan', 'rule2', { h: R.shop.mould_buffer_slots / 4 })}</li>
          <li>{t('plan', 'rule3', { p: Math.round(100 * Math.max(...R.tariffs[tariff].bands.map((b) => b.frac))) })}</li>
        </ol>
        <div className="sign">
          <div>{t('plan', 'signSup')}</div>
          <div>{t('plan', 'signOwner')}</div>
        </div>
        <p className="note">{t('app', 'modelNote')}</p>
      </div>
    </div>
  )
}
