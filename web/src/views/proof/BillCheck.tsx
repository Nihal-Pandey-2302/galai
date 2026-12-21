// /demo/bill: MSEDCL's public sample bills, every printed line against our bill engine's
// (bill.read_bill + bill.reconcile, precomputed by `galai demo-data`). The verdicts are served;
// the page only lays them out.
import { useLoad } from '../../shell/data'
import { demoBillCheck } from '../../shell/demo'
import { DICTS, useArea, useI18n, type T } from '../../shell/i18n'
import { tOr } from '../../shell/names'
import { ErrorBox, HowWeKnow, Loading, PageHeader } from '../../shell/ui'
import { usePrintOpen } from '../pilot/printOpen'
import { ReconcileCheck, type Reconcile } from '../shell/bills/Reconcile'
import { ReaderDemo } from './ReaderDemo'
import type { BillCheck as BillCheckData, PublicBill, Verdict } from './types'
import './proof.css'

const sample = () => new URLSearchParams(location.hash.split('?')[1] ?? '').get('proof') === 'sample'

async function load(): Promise<BillCheckData> {
  try {
    return (await demoBillCheck()) as unknown as BillCheckData
  } catch (e) {
    if (!sample()) throw e
    return (await import('../../fixtures/proof/bill_check.json')).default as unknown as BillCheckData
  }
}

/** A line's name: this page's list, else the bill screen's. */
export function lineName(t: T, k: string): string {
  const key = [`bill.line.${k}`, `proof.line.${k}`].find((x) => DICTS.en[x] !== undefined)
  return key ? t(key) : k
}

// verdicts in the order a reader takes them; each count says what happened to that many printed lines
const VERDICTS: [Verdict, string][] = [['match', 'match'], ['as printed', 'asPrinted'], ['differs', 'differs'], ['not printed', 'notPrinted']]
/** "30 rebuilt and matched to the paisa, 1 taken as printed": counted from the served verdicts, nothing else. */
function verdictParts(t: T, num: (v: number) => string, lines: PublicBill['lines']): string {
  return VERDICTS.map(([v, key]) => [key, lines.filter((l) => l.verdict === v).length] as const)
    .filter(([, n]) => n > 0).map(([key, n]) => t(`proof.bill.count.${key}`, { n: num(n) })).join(', ')
}

const asReconcile = (b: PublicBill): Reconcile => ({
  tariff_id: b.tariff_id, ok: b.ok,
  lines: Object.fromEntries(b.lines.map((l) => [l.line, { printed: l.printed, model: l.engine ?? 0, diff: l.diff }])),
})

export function BillCheckView() {
  return useArea('proof') ? <BillCheckPage /> : null
}

function BillCheckPage() {
  const { t, fmt } = useI18n()
  const data = useLoad(load, [])
  const bills = data.data?.bills ?? []
  // the page's one line, counted from the served verdicts: bills, lines, and lines that match
  const lines = bills.flatMap((b) => b.lines)
  return (
    <section className="pf-page">
      <PageHeader title={t('proof.bill.title')} sub={t('proof.bill.sub')} />
      {data.loading && <Loading />}
      {data.error && <ErrorBox error={data.error} onRetry={data.reload} />}
      {data.data && (
        <>
          <p className="pf-lead" role="status">{t('proof.bill.summary', { bills: fmt.num(bills.length), lines: fmt.num(lines.length), parts: verdictParts(t, (v) => fmt.num(v), lines) })}</p>
          <HowWeKnow><p>{t('proof.bill.how')}</p></HowWeKnow>
          {data.data.sample && <p className="g-help pf-sample">{t('proof.sample')}</p>}
          {bills.map((b, i) => <OneBill key={b.id} bill={b} open={i === 0} />)}
          {bills.length < 3 && <p className="g-help">{t('proof.bill.more')}</p>}
        </>
      )}
      <ReaderDemo />
    </section>
  )
}

function OneBill({ bill: b, open }: { bill: PublicBill; open: boolean }) {
  const { t, fmt, lang } = useI18n()
  const rs = (v: number | null) => (v === null ? '-' : fmt.rs(Math.abs(v) < 0.005 ? 0 : v, 2))
  const month = new Date(`${b.month}-01T00:00`).toLocaleDateString({ en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN' }[lang], { month: 'short', year: 'numeric', numberingSystem: 'latn' })
  const title = tOr(t, `proof.bill.billTitle.${b.id}`, b.title).replace('{month}', month)
  // table cells: rupees without the 'Rs' (the column says it), so the two columns fit side by side on a phone
  const n2 = (v: number | null) => (v === null ? '-' : fmt.num(Math.abs(v) < 0.005 ? 0 : v, 2))
  const headId = `pf-bill-${b.id}`
  const ref = usePrintOpen()
  // one bill per fold: the first open, the others closed (and every one open on paper)
  return (
    <details className={`k-card pf-bill ${b.ok ? 'g-rec-ok-box' : 'g-rec-bad-box'}`} open={open} ref={ref}>
      <summary className="pf-bill-sum">
        <h2 className="g-h2" id={headId}>{t(`proof.bill.kind.${b.kind}`)}</h2>
        <span className="pf-verdict">
          <ReconcileCheck reconcile={asReconcile(b)} compact />{' '}
          {/* the same verdict counts as the page's line, so the two always agree */}
          {b.lines.every((l) => l.verdict === 'match') ? t('proof.bill.allMatch', { n: b.lines.length })
            : t('proof.bill.linesParts', { n: fmt.num(b.lines.length), parts: verdictParts(t, (v) => fmt.num(v), b.lines) })}
        </span>
      </summary>
      <p className="g-tiny">
        {title} · <a href={b.source_url} target="_blank" rel="noopener noreferrer">{t('proof.bill.source')}</a>
        {' · '}{t('proof.bill.tariff', { tariff: b.tariff_id })}
      </p>
      <div className="pf-scroll" tabIndex={0}>
        <table className="g-table pf-table">
          <caption className="g-sr">{t('proof.bill.caption', { bill: title })}</caption>
          <thead>
            <tr>
              <th scope="col">{t('bill.rec.line')}</th>
              <th scope="col" className="r">{t('proof.bill.printedRs')}</th>
              <th scope="col" className="r">{t('proof.bill.oursRs')}</th>
              <th scope="col">{t('proof.bill.verdict')}</th>
            </tr>
          </thead>
          <tbody>
            {b.lines.map((l) => (
              <tr key={l.line} className={l.line === 'total' ? 'g-rec-total' : undefined}>
                <th scope="row">{lineName(t, l.line)}</th>
                <td className="r">{n2(l.printed)}</td>
                <td className="r">{n2(l.engine)}</td>
                <td><VerdictTag v={l.verdict} diff={l.diff === null ? null : rs(l.diff)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {b.open_access && <OpenAccess oa={b.open_access} />}
      <details className="g-details">
        <summary>{t('proof.bill.read')}</summary>
        {b.billing_demand.billed_kva != null && (
          <p className="g-help">{t('proof.bill.billedDemand', { kva: fmt.num(b.billing_demand.billed_kva) })}</p>
        )}
        <ul className="pf-list">
          {b.inferred.map((x) => <li key={x.field}><b title={x.field}>{tOr(t, `proof.bill.field.${x.field.replace(/\./g, '_')}`, x.field)}</b>: <span lang="en">{x.label}</span></li>)}
        </ul>
        {b.warnings.length > 0 && (
          <>
            <p className="g-help">{t('proof.bill.warnings')}</p>
            <ul className="pf-list">{b.warnings.map((w) => <li key={w} lang="en">{w}</li>)}</ul>
          </>
        )}
      </details>
    </details>
  )
}

function VerdictTag({ v, diff }: { v: Verdict; diff: string | null }) {
  const { t } = useI18n()
  const cls = v === 'match' ? 'ok' : v === 'differs' ? 'bad' : 'note'
  const key = v === 'match' ? 'match' : v === 'differs' ? 'differs' : v === 'as printed' ? 'asPrinted' : 'notPrinted'
  // a match is a tick with its name for screen readers (31 chips said the same word); anything else keeps its words
  if (v === 'match') return <span className="pf-tick" title={t('proof.bill.v.match')}><span aria-hidden="true">✓</span><span className="g-sr">{t('proof.bill.v.match')}</span></span>
  return <span className={`pf-v pf-v-${cls}`}>{t(`proof.bill.v.${key}`, { diff: diff ?? '-' })}</span>
}

const OA_ORDER = ['wheeling', 'operating', 'transmission', 'duty']

function OpenAccess({ oa }: { oa: NonNullable<PublicBill['open_access']> }) {
  const { t, fmt } = useI18n()
  const rs = (v: number | null) => (v === null ? '-' : fmt.num(v, 2))
  const keys = OA_ORDER.filter((k) => oa.lines[k]).concat(Object.keys(oa.lines).filter((k) => !OA_ORDER.includes(k)))
  const status = (s: string) => (s === 'reproduced' ? 'reproduced' : s === 'rate as printed' ? 'rateAsPrinted' : 'notReproduced')
  return (
    <div className="pf-oa">
      <h3 className="g-h3">{t('proof.bill.oa.title')}</h3>
      <p className="g-help">{t('proof.bill.oa.lead')}</p>
      <div className="pf-scroll" tabIndex={0}>
        <table className="g-table pf-table">
          <caption className="g-sr">{t('proof.bill.oa.title')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('bill.rec.line')}</th>
              <th scope="col" className="r">{t('proof.bill.printedRs')}</th>
              <th scope="col" className="r">{t('proof.bill.oursRs')}</th>
              <th scope="col">{t('proof.bill.verdict')}</th>
            </tr>
          </thead>
          <tbody>
            {keys.map((k) => {
              const l = oa.lines[k]
              const s = status(l.status)
              return (
                <tr key={k}>
                  <th scope="row">{lineName(t, `oa_${k}`)}</th>
                  <td className="r">{rs(l.printed)}</td>
                  <td className="r">{rs(l.model)}</td>
                  <td>
                    <span className={`pf-v pf-v-${s === 'reproduced' ? 'ok' : s === 'rateAsPrinted' ? 'note' : 'bad'}`}>{t(`proof.bill.oa.${s}`)}</span>
                    <details className="pf-why"><summary>{t('proof.bill.oa.why')}</summary><span lang="en">{l.why}</span></details>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="g-help">
        {t('proof.bill.oa.sums', { ok: fmt.rs(oa.reproduced_rs, 2), rate: fmt.rs(oa.rate_as_printed_rs, 2), no: fmt.rs(oa.not_reproduced_rs, 2) })}
      </p>
    </div>
  )
}
