// /demo/bill, the bill reader (row X2): Superlinked SIE on MSEDCL's public sample bills and on inputs made
// only from their pages, replayed from recorded responses (data/bill_reader.json, `galai bill-reader`).
// Three beats side by side: a photo accepted to the paisa, the owner's completion when a figure stays
// unread, and a mixed-up upload rejected. Every figure is served; nothing is computed here.
import { useLoad } from '../../shell/data'
import { demoBillReader } from '../../shell/demo'
import { useI18n } from '../../shell/i18n'
import { ErrorBox, HowWeKnow, Loading } from '../../shell/ui'
import type { Repair, ScanCall, Verdict } from '../../shell/api/types'
import { ReadLabel, VerdictDetail } from '../shell/bills/Reader'
import { fieldName } from '../shell/bills/readerLib'

interface Row {
  id: string
  kind: 'text layer' | 'sie' | 'photo' | 'bad'
  label: string
  reader: 'pdftotext' | 'sie'
  ocr_model: string | null
  ms: number | null
  credits: number
  usd: number
  calls: ScanCall[]
  verdict: Verdict
  month: string | null
  repairs: Repair[]
  second_look: { page: number; fields: string[]; values: Record<string, number> } | null
  first_pass: Verdict | null
  completion: null | { label: string; typed: Record<string, number>; before: Verdict; after: Verdict }
  sources: Array<{ file: string; url: string }>
}
interface ReaderData {
  summary: {
    all: { read: number; accepted: number; flagged: number }
    text_layer: { read: number; accepted: number }
    sie: { read: number; accepted: number; flagged: number; median_ms_per_bill: number | null; usd_per_bill: number | null; pages: number }
  }
  inputs: Row[]
}

export function ReaderDemo() {
  const { t, fmt } = useI18n()
  const data = useLoad(() => demoBillReader() as Promise<unknown> as Promise<ReaderData>, [])
  if (data.loading) return <Loading />
  if (data.error || !data.data) return <ErrorBox error={data.error} onRetry={data.reload} />
  const d = data.data
  const s = d.summary.sie
  const photo = d.inputs.find((r) => r.kind === 'photo')
  const bad = d.inputs.find((r) => r.kind === 'bad')
  return (
    <section className="pf-reader" aria-labelledby="pf-reader-h">
      <h2 className="g-h2" id="pf-reader-h">{t('proof.reader.title')}</h2>
      <p className="pf-lead">{t('proof.reader.lead', {
        n: fmt.num(s.read), ok: fmt.num(s.accepted), flagged: fmt.num(s.flagged),
        ms: s.median_ms_per_bill != null ? fmt.num(Math.round(s.median_ms_per_bill / 1000)) : '-',
        usd: s.usd_per_bill != null ? s.usd_per_bill.toFixed(3) : '-',
      })}</p>
      <p className="g-help">{t('proof.reader.recordedNote')}</p>
      <HowWeKnow><p>{t('proof.reader.how')}</p></HowWeKnow>
      <div className="pf-beats">
        {photo && <Beat tone="ok" head={t('proof.reader.beatAccepted')} row={photo} />}
        {photo?.completion && <Completion row={photo} />}
        {bad && <Beat tone="bad" head={t('proof.reader.beatRejected')} row={bad} />}
      </div>
      <details className="g-details">
        <summary>{t('proof.reader.all', { n: d.inputs.length })}</summary>
        <ul className="pf-list pf-reader-all">
          {d.inputs.map((r) => (
            <li key={r.id}>
              <span lang="en">{r.label}</span>
              <ReadLabel read={{ reader: r.reader, ocr_model: r.ocr_model, bill_ms: r.ms }} verdict={r.verdict} recorded={r.reader === 'sie'} />
              {r.reader === 'sie' && <span className="g-tiny">{t('proof.reader.cost', { credits: fmt.num(r.credits), usd: r.usd.toFixed(4), calls: r.calls.length })}</span>}
            </li>
          ))}
        </ul>
        <p className="g-help">{t('proof.reader.textLayer', { n: fmt.num(d.summary.text_layer.read), ok: fmt.num(d.summary.text_layer.accepted) })}</p>
      </details>
    </section>
  )
}

function Sources({ row }: { row: Row }) {
  const { t } = useI18n()
  return (
    <p className="g-tiny">
      {row.sources.map((x, i) => (
        <span key={x.file}>{i > 0 && ' · '}<a href={x.url} target="_blank" rel="noopener noreferrer">{t('proof.bill.source')}</a></span>
      ))}
    </p>
  )
}

function Beat({ tone, head, row }: { tone: 'ok' | 'bad'; head: string; row: Row }) {
  const { t } = useI18n()
  return (
    <article className={`k-card pf-beat ${tone === 'ok' ? 'g-rec-ok-box' : 'g-rec-bad-box'}`}>
      <h3 className="g-h3">{head}</h3>
      <p className="g-help" lang="en">{row.label}</p>
      <ReadLabel read={{ reader: row.reader, ocr_model: row.ocr_model, bill_ms: row.ms }} verdict={row.verdict} recorded />
      {row.first_pass && !row.first_pass.accepted && row.second_look && (
        <p className="g-help">{t('proof.reader.firstPass', { list: row.first_pass.fields.map((f) => fieldName(t, f)).join(', ') })}</p>
      )}
      <VerdictDetail verdict={row.verdict} repairs={row.repairs} secondLook={row.second_look} />
      <Sources row={row} />
    </article>
  )
}

function Completion({ row }: { row: Row }) {
  const { t, fmt } = useI18n()
  const c = row.completion!
  return (
    <article className="k-card pf-beat g-rec-ok-box">
      <h3 className="g-h3">{t('proof.reader.beatCompleted')}</h3>
      <p className="g-help">{t('proof.reader.ifNotRead')}</p>
      <p className="g-warn">{t('bill.reader.unread', { list: c.before.fields.map((f) => fieldName(t, f)).join(', ') })}</p>
      <dl className="g-dl pf-typed">
        {Object.entries(c.typed).map(([z, v]) => <div key={z}><dt>{t('bill.reader.zoneUnits', { zone: z })}</dt><dd>{fmt.num(v)}</dd></div>)}
      </dl>
      <p className="g-tiny">{t('proof.reader.typedLabel')}</p>
      <p className={c.after.accepted ? 'g-rec-ok' : 'g-rec-bad'}>
        {c.after.accepted ? `${t('proof.reader.afterTyped')} ✓` : `${t('bill.reader.flagged')} ✗`}
      </p>
    </article>
  )
}
