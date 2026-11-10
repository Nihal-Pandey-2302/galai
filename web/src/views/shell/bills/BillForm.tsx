// Manual bill entry, laid out like the printed HT bill: month, consumption,
// then the ToD zones with their letters and hours, then demand. The zone units
// must add up to the billed total, the same check as galai.bill.bill_record.
import { useEffect, useId, useMemo, useState } from 'react'
import { staticResults } from '../../../shell/api/client'
import type { BillIn } from '../../../shell/api/types'
import { useLoad } from '../../../shell/data'
import { useI18n } from '../../../shell/i18n'

interface Band { zone: string; start_h: number; end_h: number }
export interface ZoneInfo { zone: string; hours: string }

/** The tariff's zones in order, each with its hours ("A", "00:00 to 06:00"). */
export function zonesOf(tariff: Record<string, any> | undefined, span: (a: string, b: string) => string): ZoneInfo[] { // eslint-disable-line @typescript-eslint/no-explicit-any
  if (!tariff) return ['A', 'B', 'C', 'D'].map((zone) => ({ zone, hours: '' }))
  const bands: Band[] = tariff.tod.seasons[0].bands
  const by = new Map<string, string[]>()
  for (const b of [...bands].sort((a, c) => a.start_h - c.start_h)) {
    const h = (x: number) => `${String(Math.floor(x) % 24).padStart(2, '0')}:${String(Math.round((x % 1) * 60)).padStart(2, '0')}`
    by.set(b.zone, [...(by.get(b.zone) ?? []), span(h(b.start_h), h(b.end_h))])
  }
  return [...by.entries()].map(([zone, hs]) => ({ zone, hours: hs.join(', ') }))
}

type Num = number | ''
interface State {
  month: string; kwh: Num; kvah: Num; rkvah_lag: Num; rkvah_lead: Num
  units: Record<string, Num>; md: Record<string, Num>; billing_demand_kva: Num; contract_demand_kva: Num
  tonnage: Num; operating_days: Num
}

export function BillForm({ tariffId, onChange }: { tariffId: string; onChange: (entry: BillIn | null) => void }) {
  const { t, fmt } = useI18n()
  const id = useId()
  const lib = useLoad(() => staticResults().then((r) => r.tariff_library as Record<string, any>), []) // eslint-disable-line @typescript-eslint/no-explicit-any
  const tariff = lib.data?.[tariffId]
  const zones = useMemo(() => zonesOf(tariff, fmt.span), [tariff, fmt])
  const billing: 'kVAh' | 'kWh' = tariff?.billing_unit === 'kWh' ? 'kWh' : 'kVAh'
  const [s, setS] = useState<State>({
    month: '', kwh: '', kvah: '', rkvah_lag: '', rkvah_lead: '', units: {}, md: {},
    billing_demand_kva: '', contract_demand_kva: '', tonnage: '', operating_days: '',
  })
  const set = (patch: Partial<State>) => setS((x) => ({ ...x, ...patch }))
  const num = (v: string): Num => (v === '' ? '' : Number(v))

  const zoneSum = zones.reduce((a, z) => a + (Number(s.units[z.zone]) || 0), 0)
  const total = billing === 'kVAh' ? s.kvah : s.kwh
  const mismatch = total !== '' && zones.every((z) => s.units[z.zone] !== undefined && s.units[z.zone] !== '')
    && Math.abs(zoneSum - Number(total)) > Math.max(1, 0.001 * Number(total))

  const entry: BillIn | null = useMemo(() => {
    const ok = /^\d{4}-\d{2}$/.test(s.month) && s.kwh !== '' && (billing === 'kWh' || s.kvah !== '')
      && zones.every((z) => s.units[z.zone] !== '' && s.units[z.zone] !== undefined)
      && s.billing_demand_kva !== '' && s.contract_demand_kva !== '' && !mismatch
    if (!ok) return null
    const md = Object.fromEntries(zones.map((z) => [z.zone, s.md[z.zone] === '' || s.md[z.zone] === undefined ? null : Number(s.md[z.zone])]))
    return {
      month: s.month, kwh: Number(s.kwh), kvah: s.kvah === '' ? null : Number(s.kvah), tariff_id: tariffId,
      zone_units: Object.fromEntries(zones.map((z) => [z.zone, Number(s.units[z.zone])])),
      zone_md_kva: Object.values(md).some((v) => v !== null) ? md : null,
      billing_demand_kva: Number(s.billing_demand_kva), contract_demand_kva: Number(s.contract_demand_kva),
      tonnage: s.tonnage === '' ? null : Number(s.tonnage), operating_days: s.operating_days === '' ? null : Number(s.operating_days),
    }
  }, [s, zones, billing, tariffId, mismatch])
  useEffect(() => { onChange(entry) }, [entry]) // eslint-disable-line react-hooks/exhaustive-deps

  const numInput = (key: string, label: string, value: Num, on: (v: Num) => void, unit?: string, optional = false) => (
    <div className="g-field">
      <label htmlFor={`${id}-${key}`}>{label}{optional && <span className="g-optional"> {t('bill.optional')}</span>}</label>
      <div className="g-input-row">
        <input id={`${id}-${key}`} type="number" inputMode="decimal" min={0} step="any" value={value}
          onChange={(e) => on(num(e.target.value))} />
        {unit && <span className="g-unit">{unit}</span>}
      </div>
    </div>
  )

  return (
    <div className="g-bill">
      <div className="g-field">
        <label htmlFor={`${id}-month`}>{t('bill.month')}</label>
        <input id={`${id}-month`} type="month" value={s.month} onChange={(e) => set({ month: e.target.value })} />
      </div>
      <h3 className="g-h3">{t('bill.consumption')}</h3>
      <div className="g-grid2">
        {numInput('kwh', t('bill.kwh'), s.kwh, (v) => set({ kwh: v }), 'kWh')}
        {numInput('kvah', t('bill.kvah'), s.kvah, (v) => set({ kvah: v }), 'kVAh', billing === 'kWh')}
        {numInput('rlag', t('bill.rkvahLag'), s.rkvah_lag, (v) => set({ rkvah_lag: v }), 'RkVAh', true)}
        {numInput('rlead', t('bill.rkvahLead'), s.rkvah_lead, (v) => set({ rkvah_lead: v }), 'RkVAh', true)}
      </div>
      <h3 className="g-h3">{t('bill.zones', { unit: billing })}</h3>
      <table className="g-zone-table">
        <thead><tr><th>{t('bill.zone')}</th><th>{billing}</th><th>{t('bill.md')} <span className="g-optional">{t('bill.optional')}</span></th></tr></thead>
        <tbody>
          {zones.map((z) => (
            <tr key={z.zone}>
              <th scope="row"><b>{zoneName(t, z.zone)}</b><div className="g-tiny">{z.hours}</div></th>
              <td><input aria-label={`${zoneName(t, z.zone)} ${billing}`} type="number" inputMode="decimal" min={0} step="any"
                value={s.units[z.zone] ?? ''} onChange={(e) => set({ units: { ...s.units, [z.zone]: num(e.target.value) } })} /></td>
              <td><input aria-label={`${zoneName(t, z.zone)} ${t('bill.md')}`} type="number" inputMode="decimal" min={0} step="any"
                value={s.md[z.zone] ?? ''} onChange={(e) => set({ md: { ...s.md, [z.zone]: num(e.target.value) } })} /></td>
            </tr>
          ))}
        </tbody>
        <tfoot><tr><th>{t('bill.zoneTotal')}</th><td className={mismatch ? 'g-bad' : ''}>{fmt.num(zoneSum)}</td><td /></tr></tfoot>
      </table>
      {mismatch && <p className="g-field-error" role="alert">{t('bill.zonesMismatch', { sum: fmt.num(zoneSum), total: fmt.num(Number(total)), unit: billing })}</p>}
      <h3 className="g-h3">{t('bill.demand')}</h3>
      <div className="g-grid2">
        {numInput('bd', t('bill.billingDemand'), s.billing_demand_kva, (v) => set({ billing_demand_kva: v }), 'kVA')}
        {numInput('cd', t('bill.contractDemand'), s.contract_demand_kva, (v) => set({ contract_demand_kva: v }), 'kVA')}
      </div>
      <h3 className="g-h3">{t('bill.production')}</h3>
      <p className="g-help">{t('bill.productionHelp')}</p>
      <div className="g-grid2">
        {numInput('ton', t('bill.tonnage'), s.tonnage, (v) => set({ tonnage: v }), 't', true)}
        {numInput('days', t('bill.days'), s.operating_days, (v) => set({ operating_days: v }), undefined, true)}
      </div>
    </div>
  )
}

/** Zone letters stay as printed (A to D); other tariffs' band names are translated. */
export function zoneName(t: (k: string) => string, zone: string): string {
  return /^[A-Z]$/.test(zone) ? zone : t(`common.zone.${zone}`)
}
