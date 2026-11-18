// Add a bill to a unit: upload the MSEDCL PDF from the consumer portal, or type
// it in with the bill beside you (same field order and zone letters).
import { useId, useState } from 'react'
import type { BillIn, BillOut, MeterOut } from '../../../shell/api/types'
import { useUnit } from '../../../shell/data'
import { useI18n } from '../../../shell/i18n'
import { unitName, zoneName } from '../../../shell/names'
import type { ViewProps } from '../../../shell/router'
import { useApi } from '../../../shell/session'
import { Button, Card, ErrorBox, LinkButton, Loading, Page } from '../../../shell/ui'
import { BillForm } from './BillForm'
import { asReconcile, ReconcileCheck } from './Reconcile'

export function BillPage({ params }: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const id = useId()
  const unit = useUnit(params.unit)
  const [mode, setMode] = useState<'pdf' | 'manual' | 'meter'>('pdf')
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

  if (saved) {
    const r = saved.record
    const rec = asReconcile(saved.reconcile)
    return (
      <Page title={t('bill.savedTitle', { month: saved.month })} sub={unitName(t, u.fleet_key, u.name)} unitLine>
        {rec && <ReconcileCheck reconcile={rec} />}
        <Card>
          <dl className="g-dl">
            <div><dt>kWh</dt><dd>{fmt.num(r.kwh)}</dd></div>
            {r.kvah != null && <div><dt>kVAh</dt><dd>{fmt.num(r.kvah)}</dd></div>}
            {Object.entries(r.zone_units).map(([z, v]) => <div key={z}><dt>{zoneName(t, z)}</dt><dd>{fmt.num(v)} {r.billing_unit}</dd></div>)}
            <div><dt>{t('bill.billingDemand')}</dt><dd>{fmt.kva(r.billing_demand_kva)}</dd></div>
            {r.charges?.total != null && <div><dt>{t('unit.billTotal')}</dt><dd>{fmt.rs(r.charges.total, 2)}</dd></div>}
          </dl>
          {saved.missing.length > 0 && <p className="g-warn">{t('bill.missing', { list: saved.missing.join(', ') })}</p>}
          {saved.warnings.map((w) => <p key={String(w)} className="g-warn">{String(w)}</p>)}
        </Card>
        <div className="g-wizard-nav">
          <Button variant="quiet" onClick={() => { setSaved(null); setFile(null) }}>{t('bill.another')}</Button>
          <LinkButton href={`/u/${u.id}`}>{t('bill.backToUnit')}</LinkButton>
        </div>
      </Page>
    )
  }

  return (
    <Page title={t('bill.title')} sub={unitName(t, u.fleet_key, u.name)} unitLine>
      <div className="g-seg" role="tablist" aria-label={t('bill.title')}>
        <button role="tab" aria-selected={mode === 'pdf'} onClick={() => setMode('pdf')}>{t('bill.tabPdf')}</button>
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
      <div className="g-wizard-nav">
        <Button onClick={submit} disabled={busy || (mode === 'pdf' ? !file : mode === 'manual' ? !entry : !csv)}>{busy ? t('bill.saving') : t('bill.save')}</Button>
      </div>
    </Page>
  )
}
