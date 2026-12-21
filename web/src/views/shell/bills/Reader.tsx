// How a bill was read (galai.bill_reader, row X2) and the reader's verdict: the label line ("Read by
// Superlinked SIE · model · ms · verified"), the repair or the second look if there was one, the lines
// that disagree, the fields to type in, and the owner's completion form for unread zone units.
// Everything shown comes from the API's answer or the recorded demo file; nothing is computed here.
import { useId, useState } from 'react'
import type { ReadInfo, Repair, ScanOut, Verdict } from '../../../shell/api/types'
import { DICTS, useI18n, type T } from '../../../shell/i18n'
import { fieldName } from './readerLib'
import { Button } from '../../../shell/ui'

const short = (model?: string | null) => (model ?? '').split('/').pop()!.split(':')[0]

function lineName(t: T, k: string): string {
  return DICTS.en[`bill.line.${k}`] !== undefined ? t(`bill.line.${k}`) : k === 'total' ? t('bill.reader.total') : k
}

/** "Read by Superlinked SIE · LightOnOCR-3-4B · 41,144 ms · verified ✓" (or the text layer's line). */
export function ReadLabel({ read, verdict, recorded = false }: { read: Partial<ReadInfo> & { reader: string }; verdict: Verdict; recorded?: boolean }) {
  const { t, fmt } = useI18n()
  const ms = read.bill_ms ?? read.ms
  const mark = verdict.accepted ? `${t('bill.reader.verified')} ✓` : `${t('bill.reader.flagged')} ✗`
  const parts = read.reader === 'sie'
    ? [t('bill.reader.bySie'), short(read.ocr_model), ms != null ? t('bill.reader.ms', { ms: fmt.num(ms) }) : null, mark]
    : [t('bill.reader.byText'), t('bill.reader.noSie'), mark]
  return (
    <p className={`g-reader-label ${verdict.accepted ? 'g-rec-ok' : 'g-rec-bad'}`}>
      {recorded && <span className="g-reader-rec">{t('bill.reader.recorded')} </span>}
      {parts.filter(Boolean).join(' · ')}
    </p>
  )
}

export function RepairNote({ r }: { r: Repair }) {
  const { t, fmt } = useI18n()
  return <p className="g-help">{t('bill.reader.repair', { field: fieldName(t, r.field), read: String(r.read), used: fmt.num(r.used), total: fmt.num(r.total ?? 0) })}</p>
}

/** The verdict's details: why it is flagged, what to check or type, and any repair or second look. */
export function VerdictDetail({ verdict, repairs = [], secondLook }: {
  verdict: Verdict; repairs?: Repair[]; secondLook?: { page: number; fields: string[] } | null
}) {
  const { t, fmt } = useI18n()
  const rs = (v: number | null) => (v == null ? '-' : fmt.rs(v, 2))
  return (
    <div className="g-reader-detail">
      {verdict.accepted && <p className="g-help">{t('bill.reader.acceptedWhy')}</p>}
      {repairs.map((r) => <RepairNote key={r.field} r={r} />)}
      {secondLook && <p className="g-help">{t('bill.reader.secondLook', { page: secondLook.page, list: secondLook.fields.map((f) => fieldName(t, f)).join(', ') })}</p>}
      {verdict.reason === 'unread' && (
        <p className="g-warn">{t('bill.reader.unread', { list: verdict.fields.map((f) => fieldName(t, f)).join(', ') })}</p>
      )}
      {verdict.reason === 'line differs' && (
        <>
          <p className="g-warn">{t('bill.reader.differs')}</p>
          <ul className="g-reader-lines">
            {verdict.lines.map((l) => (
              <li key={l.line}>{t('bill.reader.lineDiff', { line: lineName(t, l.line), printed: rs(l.printed), model: rs(l.model) })}</li>
            ))}
          </ul>
          <p className="g-help">{t('bill.reader.check', { list: verdict.fields.slice(0, 6).map((f) => fieldName(t, f)).join(', ') })}</p>
        </>
      )}
      {verdict.reason === 'not rebuilt' && <p className="g-warn">{t('bill.reader.notRebuilt')}</p>}
    </div>
  )
}

/** The owner types the zone units the reader could not read; the bill is rebuilt again on save. */
export function ZoneUnitsFix({ zones, unit, onSave, busy }: { zones: string[]; unit: string; onSave: (v: Record<string, number>) => void; busy?: boolean }) {
  const { t } = useI18n()
  const id = useId()
  const [v, setV] = useState<Record<string, string>>({})
  const ok = zones.every((z) => v[z] !== undefined && v[z] !== '' && Number.isFinite(Number(v[z])))
  return (
    <form className="g-reader-fix" onSubmit={(e) => { e.preventDefault(); if (ok) onSave(Object.fromEntries(zones.map((z) => [z, Number(v[z])]))) }}>
      <p className="g-help">{t('bill.reader.fixHelp', { unit })}</p>
      <div className="g-reader-fix-row">
        {zones.map((z) => (
          <label key={z} htmlFor={`${id}-${z}`}>
            {t('bill.reader.zoneUnits', { zone: z })}
            <input id={`${id}-${z}`} inputMode="decimal" value={v[z] ?? ''} onChange={(e) => setV({ ...v, [z]: e.target.value })} />
          </label>
        ))}
      </div>
      <Button type="submit" disabled={!ok || busy}>{t('bill.reader.fixSave')}</Button>
    </form>
  )
}

export function ScanProgress({ scan }: { scan: ScanOut }) {
  const { t } = useI18n()
  if (scan.status !== 'reading') return null
  const msg = scan.step === 'extracting' || (scan.pages > 0 && scan.page >= scan.pages)
    ? t('bill.reader.extracting')
    : scan.pages > 0 ? t('bill.reader.reading', { page: scan.page, pages: scan.pages }) : t('bill.reader.starting')
  return (
    <div className="g-reader-progress" role="status" aria-live="polite">
      <progress max={Math.max(scan.pages, 1) + 1} value={scan.step === 'extracting' ? scan.pages : scan.page} />
      <span>{msg}</span>
    </div>
  )
}
