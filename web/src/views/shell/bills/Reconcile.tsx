// The bill engine checked against the printed bill (galai.bill.reconcile via
// the API): every charge line rebuilt from the bill's own units, demand and
// rates with the tariff, and compared with what the DISCOM printed.
import { useI18n } from '../../../shell/i18n'

export interface Reconcile {
  tariff_id?: string
  ok: boolean
  /** as_printed: a line carried over from the print (TCS), not rebuilt: no paisa claim on it */
  lines: Record<string, { printed: number | null; model: number; diff: number | null; as_printed?: boolean }>
  /** part B of an open-access bill (bill.reconcile_open_access), present only on such bills */
  open_access?: OpenAccess
}

export type OaStatus = 'reproduced' | 'rate as printed' | 'not reproduced'
export interface OpenAccess {
  lines: Record<string, { printed: number | null; model: number | null; diff: number | null; status: OaStatus }>
  total: number | null
  reproduced_rs: number
  rate_as_printed_rs: number
  not_reproduced_rs: number
}
const OA_STATUS: Record<OaStatus, string> = { reproduced: 'reproduced', 'rate as printed': 'rateAsPrinted', 'not reproduced': 'notReproduced' }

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
          ? t(reconcile.open_access ? 'bill.rec.okSupply' : 'bill.rec.ok', { total: rs(total.printed) })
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
                    {l.as_printed
                      ? <span className="g-range">{t('bill.rec.asPrinted')}</span>
                      : <span className="g-range">{t('bill.rec.printedDiff', { printed: rs(l.printed), diff: d === null ? '-' : rs(d) })}</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        <p className="g-help">{t('bill.rec.how', { tariff: reconcile.tariff_id ?? '' })}</p>
      </details>
      {reconcile.open_access && <OpenAccessPart oa={reconcile.open_access} rs={rs} />}
    </div>
  )
}

/** Part B of an open-access bill: each line says whether the engine rebuilt it from a sourced rate,
 *  took the rate from the bill itself, or could not rebuild it. Sums are the engine's (reconcile_open_access). */
function OpenAccessPart({ oa, rs }: { oa: OpenAccess; rs: (v: number | null) => string }) {
  const { t } = useI18n()
  const keys = Object.keys(oa.lines)
  return (
    <section className="g-rec-oa" aria-label={t('bill.oa.title')}>
      <h3 className="g-h3">{t('bill.oa.title')}</h3>
      <p className="g-rec-oa-sum">{t('bill.oa.summary', {
        total: rs(oa.total), reproduced: rs(oa.reproduced_rs), asPrinted: rs(oa.rate_as_printed_rs), not: rs(oa.not_reproduced_rs),
      })}</p>
      <table className="g-table g-rec-table">
        <thead><tr><th>{t('bill.rec.line')}</th><th className="r">{t('bill.rec.printed')}</th><th className="r">{t('bill.rec.ours')}</th></tr></thead>
        <tbody>
          {keys.map((k) => {
            const l = oa.lines[k]
            const st = OA_STATUS[l.status] ?? 'notReproduced'
            return (
              <tr key={k}>
                <th scope="row">{oaLineName(t, k)} <span className={`g-oa-tag g-oa-${st}`}>{t(`bill.oa.status.${st}`)}</span></th>
                <td className="r">{rs(l.printed)}</td>
                <td className="r">{rs(l.model)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <ul className="g-help g-rec-oa-key">
        {(['reproduced', 'rateAsPrinted', 'notReproduced'] as const).map((st) => (
          <li key={st}><b>{t(`bill.oa.status.${st}`)}</b>: {t(`bill.oa.means.${st}`)}</li>
        ))}
      </ul>
    </section>
  )
}

function oaLineName(t: (k: string) => string, k: string): string {
  const key = `bill.oa.line.${k}`
  const s = t(key)
  return s === key ? lineName(t, k) : s
}

function lineName(t: (k: string) => string, k: string): string {
  const key = `bill.line.${k}`
  const s = t(key)
  return s === key ? k : s
}
