// Add a bill to a unit: upload the MSEDCL PDF from the consumer portal, or type
// it in with the bill beside you (same field order and zone letters).
import { useId, useState } from 'react'
import type { BillIn, BillOut, MeterOut, ScanOut } from '../../../shell/api/types'
import { useUnit } from '../../../shell/data'
import { useI18n } from '../../../shell/i18n'
import { unitName, zoneName } from '../../../shell/names'
import type { ViewProps } from '../../../shell/router'
import { useApi } from '../../../shell/session'
import { Button, Card, ErrorBox, LinkButton, Loading, Page } from '../../../shell/ui'
import { BillForm } from './BillForm'
import { asReconcile, ReconcileCheck } from './Reconcile'
import { ReadLabel, RepairNote, ScanProgress, VerdictDetail, ZoneUnitsFix } from './Reader'
import { useScan } from './readerLib'

export function BillPage({ params }: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const id = useId()
  const unit = useUnit(params.unit)
  const [mode, setMode] = useState<'pdf' | 'photo' | 'manual' | 'meter'>('pdf')
  const [photos, setPhotos] = useState<File[]>([])
  const reader = useScan()
  const [file, setFile] = useState<File | null>(null)
  const [entry, setEntry] = useState<BillIn | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  const [saved, setSaved] = useState<BillOut | null>(null)
  const [csv, setCsv] = useState<File | null>(null)
  const [stamp, setStamp] = useState<'end' | 'start'>('end')
  const [meter, setMeter] = useState<MeterOut | null>(null)

  if (unit.loading) return <Loading />
  if (unit.error || !unit.data) return <ErrorBox error={unit.error} onRetry={unit.reload} />
  const u = unit.data

  async function submit() {
    setBusy(true)
    setErr(null)
    try {
      if (mode === 'photo') {
        const sc = reader.scan
        if (sc?.status === 'done' && sc.result?.record) setSaved(await api.units.bills.storeScan(u.id, sc.id))
        else await reader.start(photos)
        return
      }
      if (mode === 'meter') setMeter(await api.units.meter(u.id, csv!, stamp))
      else setSaved(mode === 'pdf' ? await api.units.bills.upload(u.id, file!) : await api.units.bills.add(u.id, entry!))
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  if (meter) {
    const months = meter.months as Array<{ month: string; md_counted_kva?: number | null }>
    return (
      <Page title={t('bill.meterSavedTitle')} sub={unitName(t, u.fleet_key, u.name)} unitLine>
        <Card>
          <p>{t('bill.meterSaved', { slots: fmt.num(meter.slots), months: months.length, bills: meter.bills.length })}</p>
          {months.length > 0 && (
            <table className="g-table">
              <thead><tr><th>{t('bill.month')}</th><th className="r">{t('bill.mdCounted')}</th></tr></thead>
              <tbody>{months.map((m) => <tr key={m.month}><th scope="row">{m.month}</th><td className="r">{m.md_counted_kva != null ? fmt.kva(m.md_counted_kva) : '-'}</td></tr>)}</tbody>
            </table>
          )}
          {!meter.has_kvah && <p className="g-warn">{t('bill.meterNoKvah')}</p>}
          {meter.warnings.map((w) => <p key={String(w)} className="g-warn">{String(w)}</p>)}
        </Card>
        <div className="g-wizard-nav"><LinkButton href={`/u/${u.id}`}>{t('bill.backToUnit')}</LinkButton></div>
      </Page>
    )
  }

  async function typeZones(v: Record<string, number>) {
    setBusy(true)
    setErr(null)
    try { setSaved(await api.units.bills.patch(u.id, saved!.id, { zone_units: v })) } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  if (saved) {
    const r = saved.record
    const rec = asReconcile(saved.reconcile)
    const unreadZones = Object.entries(r.zone_units).filter(([, v]) => v == null).map(([z]) => z)
    return (
      <Page title={t('bill.savedTitle', { month: saved.month })} sub={unitName(t, u.fleet_key, u.name)} unitLine>
        {r.read && <ReadLabel read={r.read} verdict={{ status: r.read.status, accepted: r.read.verified, reason: r.read.verified ? 'paisa match' : 'line differs', fields: [], lines: [] }} />}
        {r.read?.reader === 'sie' && !r.read.verified && unreadZones.length > 0 && (
          <ZoneUnitsFix zones={unreadZones} unit={r.billing_unit} onSave={typeZones} busy={busy} />
        )}
        {(r.repairs ?? []).map((x) => <RepairNote key={x.field} r={x} />)}
        {r.read?.reader === 'sie' && !r.read.verified && <p className="g-warn">{t('bill.reader.keptOut')}</p>}
        {err !== null && <ErrorBox error={err} />}
        {rec && <ReconcileCheck reconcile={rec} />}
        <Card>
          <dl className="g-dl">
            <div><dt>kWh</dt><dd>{fmt.num(r.kwh)}</dd></div>
            {r.kvah != null && <div><dt>kVAh</dt><dd>{fmt.num(r.kvah)}</dd></div>}
            {Object.entries(r.zone_units).map(([z, v]) => <div key={z}><dt>{zoneName(t, z)}</dt><dd>{v == null ? '-' : `${fmt.num(v)} ${r.billing_unit}`}</dd></div>)}
            <div><dt>{t('bill.billingDemand')}</dt><dd>{fmt.kva(r.billing_demand_kva)}</dd></div>
            {r.charges?.total != null && <div><dt>{t('unit.billTotal')}</dt><dd>{fmt.rs(r.charges.total, 2)}</dd></div>}
          </dl>
          {saved.missing.length > 0 && <p className="g-warn">{t('bill.missing', { list: saved.missing.join(', ') })}</p>}
          {saved.warnings.map((w) => <p key={String(w)} className="g-warn">{String(w)}</p>)}
        </Card>
        <div className="g-wizard-nav">
          <Button variant="quiet" onClick={() => { setSaved(null); setFile(null); setPhotos([]); reader.reset() }}>{t('bill.another')}</Button>
          <LinkButton href={`/u/${u.id}`}>{t('bill.backToUnit')}</LinkButton>
        </div>
      </Page>
    )
  }

  return (
    <Page title={t('bill.title')} sub={unitName(t, u.fleet_key, u.name)} unitLine>
      <div className="g-seg" role="tablist" aria-label={t('bill.title')}>
        <button role="tab" aria-selected={mode === 'pdf'} onClick={() => setMode('pdf')}>{t('bill.tabPdf')}</button>
        <button role="tab" aria-selected={mode === 'photo'} onClick={() => setMode('photo')}>{t('bill.tabPhoto')}</button>
        <button role="tab" aria-selected={mode === 'manual'} onClick={() => setMode('manual')}>{t('bill.tabManual')}</button>
        <button role="tab" aria-selected={mode === 'meter'} onClick={() => setMode('meter')}>{t('bill.tabMeter')}</button>
      </div>
      <Card>
        {mode === 'pdf' ? (
          <div className="g-field">
            <label htmlFor={`${id}-f`}>{t('wizard.bill.file')}</label>
            <input id={`${id}-f`} type="file" accept="application/pdf,.pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <p className="g-help">{t('wizard.bill.fileHelp')}</p>
          </div>
        ) : mode === 'photo' ? (
          <>
            <div className="g-field">
              <label htmlFor={`${id}-ph`}>{t('bill.reader.files')}</label>
              <input id={`${id}-ph`} type="file" multiple accept="image/jpeg,image/png,image/webp,application/pdf,.pdf"
                onChange={(e) => { setPhotos(Array.from(e.target.files ?? [])); reader.reset() }} />
              <p className="g-help">{t('bill.reader.filesHelp')}</p>
              <p className="g-help">{t('bill.reader.privacy')}</p>
            </div>
            {reader.scan && <ScanProgress scan={reader.scan} />}
            {reader.scan?.status === 'error' && <p className="g-warn" role="alert">{t('bill.reader.failed', { error: reader.scan.error ?? '' })}</p>}
            {reader.scan?.status === 'done' && reader.scan.result && (
              <ScanResult res={reader.scan.result} />
            )}
          </>
        ) : mode === 'manual' ? (
          <BillForm tariffId={u.tariff_id} onChange={setEntry} />
        ) : (
          <>
            <div className="g-field">
              <label htmlFor={`${id}-csv`}>{t('bill.meterFile')}</label>
              <input id={`${id}-csv`} type="file" accept=".csv,text/csv" onChange={(e) => setCsv(e.target.files?.[0] ?? null)} />
              <p className="g-help">{t('bill.meterHelp')}</p>
            </div>
            <div className="g-field">
              <label htmlFor={`${id}-stamp`}>{t('bill.stamp')}</label>
              <select id={`${id}-stamp`} value={stamp} onChange={(e) => setStamp(e.target.value as 'end' | 'start')}>
                <option value="end">{t('bill.stampEnd')}</option>
                <option value="start">{t('bill.stampStart')}</option>
              </select>
            </div>
          </>
        )}
      </Card>
      {err !== null && <ErrorBox error={err} />}
      {reader.err !== null && <ErrorBox error={reader.err} />}
      <div className="g-wizard-nav">
        {mode === 'photo' ? (
          <Button onClick={submit} disabled={busy || reader.scan?.status === 'reading' || (!reader.scan?.result?.record && photos.length === 0)}>
            {reader.scan?.status === 'done' && reader.scan.result?.record ? t('bill.save') : t('bill.reader.read')}
          </Button>
        ) : (
          <Button onClick={submit} disabled={busy || (mode === 'pdf' ? !file : mode === 'manual' ? !entry : !csv)}>{busy ? t('bill.saving') : t('bill.save')}</Button>
        )}
      </div>
    </Page>
  )
}

function ScanResult({ res }: { res: NonNullable<ScanOut['result']> }) {
  const { t, fmt } = useI18n()
  const r = res.record
  return (
    <div className={`g-rec ${res.verdict.accepted ? 'g-rec-ok-box' : 'g-rec-bad-box'}`}>
      <ReadLabel read={{ ...res.read, bill_ms: res.read.reader === 'sie' ? res.read.ms : null }} verdict={res.verdict} />
      {r && <p className="g-help">{t('bill.reader.got', { month: r.month, total: r.charges?.total != null ? fmt.rs(r.charges.total, 2) : '-' })}</p>}
      <VerdictDetail verdict={res.verdict} repairs={r?.repairs} secondLook={r?.second_look} />
      {!res.verdict.accepted && r && <p className="g-help">{t('bill.reader.saveFlagged')}</p>}
    </div>
  )
}
