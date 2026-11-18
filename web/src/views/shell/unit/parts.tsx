// Pieces of a unit's page that the wizard's result screen also shows.
import type { ReactNode } from 'react'
import type { Calibration, Provenance } from '../../../shell/api/types'
import { useI18n, type T } from '../../../shell/i18n'
import type { Fmt } from '../../../shell/fmt'
import { useSession } from '../../../shell/session'
import { Card, Marker } from '../../../shell/ui'
import { useOpenForPrint } from '../../../shell/print'
import { KIND_ORDER, kindOf, type Kind } from './provenance'

const FITTED: Array<{ key: string; unit: 'kwhT' | 'kw' }> = [
  { key: 'melt_kwh_per_good_t', unit: 'kwhT' },
  { key: 'furnace_kwh_per_good_t', unit: 'kwhT' },
  { key: 'base_kw', unit: 'kw' },
  { key: 'off_shift_kw', unit: 'kw' },
]

/** The calibration's reasons come from the model as English sentences. The first one, how well the bills pin
 *  down melting per good tonne, is said again from its two figures with the plural form of the screen's language;
 *  any other reason is shown as written. Nothing is worked out here. */
const MELT_REASON = /^melt kWh per good tonne known to \+\/-(\d+)% from (\d+) bill\(s\)$/
function reasonText(r: string, t: T, fmt: Fmt, lang: string): string {
  const m = MELT_REASON.exec(r)
  if (!m) return r
  const n = Number(m[2])
  return t(`unit.reasonMelt.${new Intl.PluralRules(lang).select(n) === 'one' ? 'one' : 'other'}`, { pct: m[1], n: fmt.num(n) })
}

/** How well the bills pin the unit down. `folded` (the unit's page): one line, the confidence and what it
 *  means, with the fitted values, the ranges and the reasons one tap away; open on paper. `actions` sit inside. */
export function CalibrationCard({ cal, folded = false, actions }: { cal: Calibration; folded?: boolean; actions?: ReactNode }) {
  const { t } = useI18n()
  const conf = cal.confidence as 'high' | 'medium' | 'low'
  const line = (
    <>
      <span className="g-confidence">{t('unit.confidence')}: <span className={`g-conf g-conf-${conf}`}>{t(`unit.conf.${conf}`)}</span></span>
      <span className="g-help">{t(`unit.confHelp.${conf}`)}</span>
    </>
  )
  const ref = useOpenForPrint()
  if (!folded) return <Card title={t('unit.calibration')}><p className="g-confidence-line">{line}</p><CalibrationBody cal={cal} />{actions}</Card>
  return (
    <section className="k-card st-fold">
      <h2 className="k-h2">{t('unit.calibration')}</h2>
      <details ref={ref}>
        <summary><span className="st-fold-line">{line}</span></summary>
        <div className="st-fold-body"><CalibrationBody cal={cal} />{actions}</div>
      </details>
    </section>
  )
}

function CalibrationBody({ cal }: { cal: Calibration }) {
  const { t, fmt, lang } = useI18n()
  const conf = cal.confidence as 'high' | 'medium' | 'low'
  const fitted = cal.fitted as Record<string, { value: number; low: number; high: number }>
  return (
    <>
      <table className="g-table">
        <thead><tr><th>{t('unit.fitted')}</th><th className="r">{t('unit.value')}</th></tr></thead>
        <tbody>
          {FITTED.filter((f) => fitted[f.key]).map((f) => {
            const r = fitted[f.key]
            const fn = f.unit === 'kwhT' ? fmt.kwhT : fmt.kw
            return (
              <tr key={f.key}>
                <th scope="row">{t(`unit.fit.${f.key}`)} <Marker kind="model" /></th>
                <td className="r">{fn(r.value)}<span className="g-range">{t('unit.range')}: {fmt.range(r.low, r.high, (v) => fmt.num(v))}</span></td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {conf !== 'high' && <p className="g-help">{t('unit.raise')}</p>}
      {cal.reasons?.length > 0 && (
        <div className="g-reasons">
          <h3 className="g-h3">{t('unit.why')}</h3>
          <ul>{cal.reasons.map((r) => <li key={r}>{reasonText(r, t, fmt, lang)}</li>)}</ul>
        </div>
      )}
    </>
  )
}

/** Where each value of the unit's model came from, in plain words; collapsed until asked. */
export function ProvenanceList({ provenance, synthetic = false }: { provenance: Provenance; synthetic?: boolean }) {
  const { t } = useI18n()
  const { role } = useSession()
  const rows = Object.entries(provenance)
    .map(([key, value]) => ({ key, value, kind: kindOf(key, value, synthetic), label: fieldLabel(t, key) }))
    .sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind) || a.label.localeCompare(b.label))
  const count = (k: Kind) => rows.filter((r) => r.kind === k).length
  return (
    <>
      <ul className="g-prov-summary">
        {KIND_ORDER.filter((k) => count(k) > 0).map((k) => (
          <li key={k}><b>{count(k)}</b> {t(`unit.prov.kind.${k}`)}</li>
        ))}
      </ul>
      <details className="g-details">
        <summary>{t('unit.provenanceShow')}</summary>
        <ul className="g-prov">
          {rows.map((r) => (
            <li key={r.key}>
              <span className="g-prov-label" title={r.key}>{r.label}</span>
              <span className={`g-prov-kind g-prov-${r.kind}`}>{t(`unit.prov.kind.${r.kind}`)}</span>
              {role === 'auditor' && <span className="g-prov-raw" title={r.key}>{r.value}</span>}
            </li>
          ))}
        </ul>
      </details>
    </>
  )
}

/** A field's name from the locales; an unknown field shows its path. */
function fieldLabel(t: (k: string) => string, key: string): string {
  for (const k of [`unit.prov.f.${key}`, `unit.prov.f.${key}.list`]) {
    const s = t(k)
    if (s !== k) return s
  }
  return key
}
