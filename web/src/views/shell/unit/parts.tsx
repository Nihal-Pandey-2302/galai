// Pieces of a unit's page that the wizard's result screen also shows.
import type { Calibration, Provenance } from '../../../shell/api/types'
import { useI18n } from '../../../shell/i18n'
import { Card, Marker } from '../../../shell/ui'

const FITTED: Array<{ key: string; unit: 'kwhT' | 'kw' }> = [
  { key: 'melt_kwh_per_good_t', unit: 'kwhT' },
  { key: 'furnace_kwh_per_good_t', unit: 'kwhT' },
  { key: 'base_kw', unit: 'kw' },
  { key: 'off_shift_kw', unit: 'kw' },
]

export function CalibrationCard({ cal }: { cal: Calibration }) {
  const { t, fmt } = useI18n()
  const conf = cal.confidence as 'high' | 'medium' | 'low'
  const fitted = cal.fitted as Record<string, { value: number; low: number; high: number }>
  return (
    <Card title={t('unit.calibration')}>
      <p className="g-confidence">
        {t('unit.confidence')}: <span className={`g-conf g-conf-${conf}`}>{t(`unit.conf.${conf}`)}</span>
      </p>
      <p className="g-help">{t(`unit.confHelp.${conf}`)}</p>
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
      {cal.reasons?.length > 0 && (
        <details className="g-details">
          <summary>{t('unit.why')}</summary>
          <ul>{cal.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        </details>
      )}
    </Card>
  )
}

/** Where each value of the unit's model came from: the owner, a source, or the archetype default. */
export function ProvenanceList({ provenance, open = false }: { provenance: Provenance; open?: boolean }) {
  const { t } = useI18n()
  const entries = Object.entries(provenance).sort(([a], [b]) => a.localeCompare(b))
  const defaults = entries.filter(([, v]) => v.startsWith('default'))
  return (
    <>
      <p>{t('unit.provenanceSummary', { owner: entries.length - defaults.length, defaults: defaults.length })}</p>
      <details className="g-details" open={open}>
        <summary>{t('unit.provenanceShow')}</summary>
        <table className="g-table">
          <tbody>
            {entries.map(([k, v]) => (
              <tr key={k}>
                <th scope="row"><code>{k}</code></th>
                <td>{v.startsWith('default') || v.startsWith('derived') ? <Marker kind="assumption" /> : null} {v}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  )
}
