// Add a bill to a unit: upload the MSEDCL PDF from the consumer portal, or type
// it in with the bill beside you (same field order and zone letters).
import { useId, useState } from 'react'
import type { BillIn, BillOut } from '../../../shell/api/types'
import { useUnit } from '../../../shell/data'
import { useI18n } from '../../../shell/i18n'
import type { ViewProps } from '../../../shell/router'
import { useApi } from '../../../shell/session'
import { Button, Card, ErrorBox, LinkButton, Loading, Page } from '../../../shell/ui'
import { BillForm, zoneName } from './BillForm'

export function BillPage({ params }: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const id = useId()
  const unit = useUnit(params.unit)
  const [mode, setMode] = useState<'pdf' | 'manual'>('pdf')
  const [file, setFile] = useState<File | null>(null)
  const [entry, setEntry] = useState<BillIn | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  const [saved, setSaved] = useState<BillOut | null>(null)

  if (unit.loading) return <Loading />
  if (unit.error || !unit.data) return <ErrorBox error={unit.error} onRetry={unit.reload} />
  const u = unit.data

  async function submit() {
    setBusy(true)
    setErr(null)
    try {
      setSaved(mode === 'pdf' ? await api.units.bills.upload(u.id, file!) : await api.units.bills.add(u.id, entry!))
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  if (saved) {
    const r = saved.record
    return (
      <Page title={t('bill.savedTitle', { month: saved.month })} sub={u.name}>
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
    <Page title={t('bill.title')} sub={u.name}>
      <div className="g-seg" role="tablist" aria-label={t('bill.title')}>
        <button role="tab" aria-selected={mode === 'pdf'} onClick={() => setMode('pdf')}>{t('bill.tabPdf')}</button>
        <button role="tab" aria-selected={mode === 'manual'} onClick={() => setMode('manual')}>{t('bill.tabManual')}</button>
      </div>
      <Card>
        {mode === 'pdf' ? (
          <div className="g-field">
            <label htmlFor={`${id}-f`}>{t('wizard.bill.file')}</label>
            <input id={`${id}-f`} type="file" accept="application/pdf,.pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <p className="g-help">{t('wizard.bill.fileHelp')}</p>
          </div>
        ) : (
          <BillForm tariffId={u.tariff_id} onChange={setEntry} />
        )}
      </Card>
      {err !== null && <ErrorBox error={err} />}
      <div className="g-wizard-nav">
        <Button onClick={submit} disabled={busy || (mode === 'pdf' ? !file : !entry)}>{busy ? t('bill.saving') : t('bill.save')}</Button>
      </div>
    </Page>
  )
}
