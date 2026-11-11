// The bill engine checked against the printed bill (galai.bill.reconcile via
// the API): every charge line rebuilt from the bill's own units, demand and
// rates with the tariff, and compared with what the DISCOM printed.
import { useI18n } from '../../../shell/i18n'

export interface Reconcile {
  tariff_id?: string
  ok: boolean
  lines: Record<string, { printed: number | null; model: number; diff: number | null }>
}

/** Bill order: energy, ToD, demand (and any excess), wheeling, FAC, duty, tax on sale, then the total;
 *  the prompt payment discount is printed after it. */
const ORDER = ['energy', 'tod', 'demand', 'excess_demand', 'wheeling', 'fac', 'duty', 'tax_on_sale', 'tcs',
  'debit_adjustment', 'lf_incentive', 'total', 'ppd']
const PAISA = 0.01

export function asReconcile(x: unknown): Reconcile | null {
  const r = x as Reconcile | null | undefined
  return r && typeof r === 'object' && r.lines && typeof r.ok === 'boolean' ? r : null
}

export function ReconcileCheck({ reconcile, compact = false }: { reconcile: Reconcile; compact?: boolean }) {
  const { t, fmt } = useI18n()
  const total = reconcile.lines.total
  const lines = ORDER.filter((k) => reconcile.lines[k]).concat(Object.keys(reconcile.lines).filter((k) => !ORDER.includes(k)))
  const off = lines.filter((k) => {
    const d = reconcile.lines[k].diff
    return d === null || Math.abs(d) > PAISA
  })
  // under half a paisa is zero (no 'Rs -0.00' from floating point)
  const rs = (v: number | null) => (v === null ? '-' : fmt.rs(Math.abs(v) < 0.005 ? 0 : v, 2))
  if (compact) {
    return reconcile.ok
      ? <span className="g-rec-ok">{t('bill.rec.okShort')}</span>
      : <span className="g-rec-bad">{off.length === 1 ? t('bill.rec.badShort1') : t('bill.rec.badShort', { n: off.length })}</span>
  }
  return (
    <div className={`g-rec ${reconcile.ok ? 'g-rec-ok-box' : 'g-rec-bad-box'}`}>
      <p className="g-rec-head" role="status">
        {reconcile.ok && total?.printed != null
          ? t('bill.rec.ok', { total: rs(total.printed) })
          : off.length === 1 ? t('bill.rec.bad1') : t('bill.rec.bad', { n: off.length })}
      </p>
      {!reconcile.ok && (
        <ul className="g-rec-off">
          {off.map((k) => (
            <li key={k}>
              {lineName(t, k)}: {t('bill.rec.offLine', {
                ours: rs(reconcile.lines[k].model), printed: rs(reconcile.lines[k].printed),
                diff: reconcile.lines[k].diff === null ? t('bill.rec.notPrinted') : rs(reconcile.lines[k].diff),
              })}
            </li>
          ))}
        </ul>
      )}
      <details className="g-details">
        <summary>{t('bill.rec.show')}</summary>
        <table className="g-table g-rec-table">
          <thead><tr><th>{t('bill.rec.line')}</th><th className="r">{t('bill.rec.ours')}</th></tr></thead>
          <tbody>
            {lines.map((k) => {
              const l = reconcile.lines[k]
              const d = l.diff === null ? null : Math.abs(l.diff) < 0.005 ? 0 : l.diff
              return (
                <tr key={k} className={k === 'total' ? 'g-rec-total' : undefined}>
                  <th scope="row">{lineName(t, k)}</th>
                  <td className="r">
                    {rs(l.model)}
                    <span className="g-range">{t('bill.rec.printedDiff', { printed: rs(l.printed), diff: d === null ? '-' : rs(d) })}</span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        <p className="g-help">{t('bill.rec.how', { tariff: reconcile.tariff_id ?? '' })}</p>
      </details>
    </div>
  )
}

function lineName(t: (k: string) => string, k: string): string {
  const key = `bill.line.${k}`
  const s = t(key)
  return s === key ? k : s
}
