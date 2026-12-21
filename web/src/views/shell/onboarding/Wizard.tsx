// Onboarding (docs/PRODUCT.md 3.1): five steps, then the unit is created from
// the answers (POST /units, galai.fleet.onboard), its bill is read or entered,
// and calibration says how sure the model is. Every question has a default from
// the Kolhapur archetype; "I don't know" uses it and the result says so.
import { useId, useState } from 'react'
import type { BillOut, Calibration, OnboardingForm, Provenance, ScanOut, TariffSummary, Unit } from '../../../shell/api/types'
import { useLoad } from '../../../shell/data'
import { useI18n } from '../../../shell/i18n'
import type { ViewProps } from '../../../shell/router'
import { useApi } from '../../../shell/session'
import { Button, Card, Drawer, ErrorBox, Page } from '../../../shell/ui'
import { BillForm } from '../bills/BillForm'
import { ReadLabel, ScanProgress } from '../bills/Reader'
import { scanAndWait } from '../bills/readerLib'
import { CalibrationCard, ProvenanceList } from '../unit/parts'
import { Choice, Field, NumberAnswer } from '../fields'
import { billTonnage, CLUSTERS, DEFAULTS, errors, initialState, toForm, type WizardState } from './form'

const STEPS = ['unit', 'bill', 'furnaces', 'shop', 'output'] as const

export function Wizard({ navigate }: ViewProps) {
  const { t } = useI18n()
  const [s, setS] = useState<WizardState>(initialState)
  const [step, setStep] = useState(0)
  const [tried, setTried] = useState(false)
  const [done, setDone] = useState<{ unit: Unit; provenance: Provenance; calibration?: Calibration; calError?: unknown; billError?: unknown; read?: BillOut } | null>(null)
  const [scan, setScan] = useState<ScanOut | null>(null)
  const [busy, setBusy] = useState(false)
  const [fail, setFail] = useState<unknown>(null)
  const api = useApi()
  const errs = errors(s, step)
  const err = (k: string) => tried && errs.includes(k) && t(`wizard.err.${k}`)
  const up = <K extends keyof WizardState>(k: K, patch: Partial<WizardState[K]>) => setS((x) => ({ ...x, [k]: { ...x[k], ...patch } }))

  const next = () => {
    setTried(true)
    if (errs.length) return
    setTried(false)
    setStep((n) => n + 1)
    window.scrollTo?.(0, 0)
  }

  async function create() {
    setBusy(true)
    setFail(null)
    const form: OnboardingForm = toForm(s)
    try {
      const unit = await api.units.create(form)
      const result: NonNullable<typeof done> = { unit, provenance: unit.provenance as Provenance }
      try {
        const tonnage = billTonnage(s)
        if (s.bill.mode === 'pdf' && s.bill.file) await api.units.bills.upload(unit.id, s.bill.file, { tonnage })
        if (s.bill.mode === 'manual' && s.bill.entry) await api.units.bills.add(unit.id, { ...s.bill.entry, tonnage: tonnage ?? null })
        if (s.bill.mode === 'photo' && s.bill.photos?.length) {
          const sc = await scanAndWait(api, s.bill.photos, setScan)
          if (sc.status !== 'done' || !sc.result?.record) throw new Error(t('bill.reader.failed', { error: sc.error ?? '' }))
          result.read = await api.units.bills.storeScan(unit.id, sc.id, { tonnage })
        }
        if (s.bill.mode !== 'none') {
          try { result.calibration = await api.units.calibrate(unit.id) } catch (e) { result.calError = e }
        }
      } catch (e) { result.billError = e }
      setDone(result)
    } catch (e) {
      setFail(e)
    } finally {
      setBusy(false)
    }
  }

  if (done) return <Result {...done} onOpen={() => navigate(`/u/${done.unit.id}`)} />

  return (
    <Page title={t('wizard.title')} sub={step < STEPS.length ? t('wizard.stepOf', { n: step + 1, of: STEPS.length, name: t(`wizard.step.${STEPS[step]}`) }) : t('wizard.review')}>
      <ol className="g-steps" aria-label={t('wizard.progress')}>
        {STEPS.map((k, i) => <li key={k} aria-current={i === step ? 'step' : undefined} className={i < step ? 'g-step-done' : ''}>{t(`wizard.step.${k}`)}</li>)}
      </ol>
      <Card>
        {step === 0 && <StepUnit s={s} up={up} err={err} />}
        {step === 1 && <StepBill s={s} up={up} err={err} />}
        {step === 2 && <StepFurnaces s={s} up={up} err={err} />}
        {step === 3 && <StepShop s={s} up={up} err={err} />}
        {step === 4 && <StepOutput s={s} up={up} err={err} />}
        {step === 5 && <Review s={s} />}
      </Card>
      {fail !== null && <ErrorBox error={fail} />}
      <div className="g-wizard-nav">
        {step > 0 && <Button variant="quiet" onClick={() => setStep((n) => n - 1)} disabled={busy}>{t('wizard.back')}</Button>}
        {step < STEPS.length && <Button onClick={next}>{t('wizard.next')}</Button>}
        {step === STEPS.length && <Button onClick={create} disabled={busy}>{busy ? t('wizard.creating') : t('wizard.create')}</Button>}
        {busy && scan && <ScanProgress scan={scan} />}
      </div>
    </Page>
  )
}

type StepProps = {
  s: WizardState
  up: <K extends keyof WizardState>(k: K, patch: Partial<WizardState[K]>) => void
  err: (k: string) => string | false
}

function StepUnit({ s, up, err }: StepProps) {
  const { t } = useI18n()
  const api = useApi()
  const id = useId()
  const tariffs = useLoad<TariffSummary[]>(() => api.tariffs.list(), [api])
  return (
    <>
      <Field id={`${id}-name`} label={t('wizard.unit.name')} help={t('wizard.unit.nameHelp')} error={err('unit.name')}>
        <input id={`${id}-name`} value={s.unit.name} onChange={(e) => up('unit', { name: e.target.value })} autoComplete="organization" />
      </Field>
      <Field id={`${id}-cluster`} label={t('wizard.unit.cluster')} help={t('wizard.unit.clusterHelp')}>
        <select id={`${id}-cluster`} value={s.unit.cluster}
          onChange={(e) => up('unit', { cluster: e.target.value, tariff_id: CLUSTERS[e.target.value] ?? s.unit.tariff_id })}>
          {Object.keys(CLUSTERS).map((c) => <option key={c} value={c}>{t(`wizard.cluster.${c}`)}</option>)}
          <option value="Other">{t('wizard.cluster.Other')}</option>
        </select>
      </Field>
      <Field id={`${id}-tariff`} label={t('wizard.unit.tariff')} help={t('wizard.unit.tariffHelp')} error={err('unit.tariff_id')}>
        <select id={`${id}-tariff`} value={s.unit.tariff_id} onChange={(e) => up('unit', { tariff_id: e.target.value })}>
          {(tariffs.data ?? []).filter((x) => !x.id.startsWith('msedcl/ht-ia/2024')).map((x) => (
            <option key={x.id} value={x.id}>{x.name} ({x.discom}, {x.effective_from})</option>
          ))}
        </select>
      </Field>
    </>
  )
}

function StepBill({ s, up, err }: StepProps) {
  const { t } = useI18n()
  const id = useId()
  const modes = ['pdf', 'photo', 'manual', 'none'] as const
  return (
    <>
      <fieldset className="g-field g-choice">
        <legend>{t('wizard.bill.how')}</legend>
        <div className="g-choice-opts g-choice-col">
          {modes.map((m) => (
            <label key={m} className="g-pill">
              <input type="radio" name={`${id}-mode`} checked={s.bill.mode === m} onChange={() => up('bill', { mode: m })} />
              <span>{t(`wizard.bill.${m}`)}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {s.bill.mode === 'pdf' && (
        <Field id={`${id}-file`} label={t('wizard.bill.file')} help={t('wizard.bill.fileHelp')} error={err('bill.file')}>
          <input id={`${id}-file`} type="file" accept="application/pdf,.pdf" onChange={(e) => up('bill', { file: e.target.files?.[0] ?? null })} />
        </Field>
      )}
      {s.bill.mode === 'photo' && (
        <Field id={`${id}-photos`} label={t('bill.reader.files')} help={`${t('bill.reader.filesHelp')} ${t('bill.reader.privacy')}`} error={err('bill.photos')}>
          <input id={`${id}-photos`} type="file" multiple accept="image/jpeg,image/png,image/webp,application/pdf,.pdf"
            onChange={(e) => up('bill', { photos: Array.from(e.target.files ?? []) })} />
        </Field>
      )}
      {s.bill.mode === 'manual' && (
        <>
          <BillForm tariffId={s.unit.tariff_id} onChange={(entry) => up('bill', { entry })} />
          {err('bill.entry') && <p className="g-field-error" role="alert">{err('bill.entry')}</p>}
        </>
      )}
      {s.bill.mode === 'none' && <p className="g-help">{t('wizard.bill.noneHelp')}</p>}
      {(s.bill.mode === 'pdf' || s.bill.mode === 'photo') && (
        <NumberAnswer label={t('wizard.bill.tonnage')} help={t('wizard.bill.tonnageHelp')} value={s.bill.tonnage}
          onChange={(v) => up('bill', { tonnage: v })} unit="t" min={0} />
      )}
      <NumberAnswer label={t('wizard.bill.pf')} help={t('wizard.bill.pfHelp')} value={s.bill.pf} onChange={(v) => up('bill', { pf: v })}
        fallback={DEFAULTS.pf} step={0.01} error={err('bill.pf')} />
      <NumberAnswer label={t('wizard.bill.cd')} help={t('wizard.bill.cdHelp')} value={s.bill.cd} onChange={(v) => up('bill', { cd: v })}
        unit="kVA" fallback={t('wizard.bill.cdDerived')} />
    </>
  )
}

function StepFurnaces({ s, up, err }: StepProps) {
  const { t } = useI18n()
  const id = useId()
  const f = s.furnaces
  const kwDefault = typeof f.capacity_t === 'number' ? `${Math.round(f.capacity_t * DEFAULTS.kw_per_t)} kW` : t('wizard.furnaces.kwPerT')
  return (
    <>
      <Field id={`${id}-count`} label={t('wizard.furnaces.count')} error={err('furnaces.count')}>
        <div className="g-stepper">
          <button type="button" className="g-btn g-btn-quiet" aria-label={t('wizard.less')} onClick={() => up('furnaces', { count: Math.max(1, f.count - 1) })}>-</button>
          <input id={`${id}-count`} type="number" min={1} max={6} value={f.count} onChange={(e) => up('furnaces', { count: Number(e.target.value) })} />
          <button type="button" className="g-btn g-btn-quiet" aria-label={t('wizard.more')} onClick={() => up('furnaces', { count: Math.min(6, f.count + 1) })}>+</button>
        </div>
      </Field>
      <NumberAnswer label={t('wizard.furnaces.capacity')} help={t('wizard.furnaces.capacityHelp')} value={f.capacity_t}
        onChange={(v) => up('furnaces', { capacity_t: v })} unit="t" step={0.1} min={0.05} error={err('furnaces.capacity_t')} />
      <NumberAnswer label={t('wizard.furnaces.kw')} help={t('wizard.furnaces.kwHelp')} value={f.rated_kw}
        onChange={(v) => up('furnaces', { rated_kw: v })} unit="kW" fallback={kwDefault} error={err('furnaces.rated_kw')} />
      <Choice label={t('wizard.furnaces.type')} value={f.type} onChange={(v) => up('furnaces', { type: v })}
        options={[{ value: 'thyristor', label: t('wizard.furnaces.thyristor') }, { value: 'igbt', label: t('wizard.furnaces.igbt') }]}
        fallback={t('wizard.furnaces.thyristor')} />
      <label className="g-check">
        <input type="checkbox" checked={f.has_lid} onChange={(e) => up('furnaces', { has_lid: e.target.checked })} />
        {t('wizard.furnaces.lid')}
      </label>
      {f.count > 1 && (
        <>
          <Choice label={t('wizard.supply.together')} help={t('wizard.supply.togetherHelp')} value={s.supply.together}
            onChange={(v) => up('supply', { together: v })} fallback={t('wizard.supply.yes')}
            options={[{ value: 'yes', label: t('wizard.supply.yes') }, { value: 'no', label: t('wizard.supply.no') }]} />
          {s.supply.together === 'yes' && (
            <NumberAnswer label={t('wizard.supply.kw')} help={t('wizard.supply.kwHelp')} value={s.supply.kw}
              onChange={(v) => up('supply', { kw: v })} unit="kW" fallback={t('wizard.supply.kwAll')} />
          )}
        </>
      )}
    </>
  )
}

function StepShop({ s, up, err }: StepProps) {
  const { t, fmt } = useI18n()
  const sh = s.shop
  const setShift = (i: number, j: number, v: string) =>
    up('shop', { shifts: sh.shifts.map((x, k) => (k === i ? (j === 0 ? [v, x[1]] : [x[0], v]) : x)) })
  return (
    <>
      <fieldset className={`g-field${err('shop.shifts') ? ' g-field-bad' : ''}`}>
        <legend>{t('wizard.shop.shifts')}</legend>
        <p className="g-help">{t('wizard.shop.shiftsHelp')}</p>
        {!sh.shifts_unknown && sh.shifts.map((x, i) => (
          <div className="g-shift" key={i}>
            <label>{t('wizard.shop.from')} <input type="time" step={900} value={x[0]} onChange={(e) => setShift(i, 0, e.target.value)} /></label>
            <label>{t('wizard.shop.to')} <input type="time" step={900} value={x[1]} onChange={(e) => setShift(i, 1, e.target.value)} /></label>
            {sh.shifts.length > 1 && (
              <button type="button" className="g-btn g-btn-quiet g-btn-small" onClick={() => up('shop', { shifts: sh.shifts.filter((_y, k) => k !== i) })}>
                {t('wizard.shop.remove')}
              </button>
            )}
          </div>
        ))}
        {!sh.shifts_unknown && sh.shifts.length < 3 && (
          <button type="button" className="g-btn g-btn-quiet g-btn-small" onClick={() => up('shop', { shifts: [...sh.shifts, ['', '']] })}>
            {t('wizard.shop.add')}
          </button>
        )}
        <label className="g-check">
          <input type="checkbox" checked={sh.shifts_unknown} onChange={(e) => up('shop', { shifts_unknown: e.target.checked })} />
          {t('wizard.dontKnow', { v: fmt.span(DEFAULTS.shift[0], DEFAULTS.shift[1]) })}
        </label>
        {err('shop.shifts') && <p className="g-field-error" role="alert">{err('shop.shifts')}</p>}
      </fieldset>
      <NumberAnswer label={t('wizard.shop.sg')} help={t('wizard.shop.sgHelp')} value={sh.sg_share_pct} unit="%"
        onChange={(v) => up('shop', { sg_share_pct: v })} fallback="0%" min={0} error={err('shop.sg_share_pct')} />
      <Drawer title={t('wizard.advanced')}>
        <NumberAnswer label={t('wizard.shop.buffer')} help={t('wizard.shop.bufferHelp')} value={sh.mould_buffer_h} unit="h"
          onChange={(v) => up('shop', { mould_buffer_h: v })} fallback={`${DEFAULTS.mould_buffer_h} h`} step={0.25} />
        <NumberAnswer label={t('wizard.shop.cap')} help={t('wizard.shop.capHelp')} value={sh.mould_cap_factor}
          onChange={(v) => up('shop', { mould_cap_factor: v })} fallback={DEFAULTS.mould_cap_factor} step={0.05} />
        <NumberAnswer label={t('wizard.shop.waiting')} help={t('wizard.shop.waitingHelp')} value={sh.mould_max_waiting_heats}
          onChange={(v) => up('shop', { mould_max_waiting_heats: v })} fallback={DEFAULTS.mould_max_waiting_heats} step={0.5} />
      </Drawer>
    </>
  )
}

function StepOutput({ s, up, err }: StepProps) {
  const { t } = useI18n()
  const p = s.priors
  return (
    <>
      <NumberAnswer label={t('wizard.output.tonnage')} help={t('wizard.output.tonnageHelp')} value={s.output.good_t_month}
        onChange={(v) => up('output', { good_t_month: v })} unit={t('wizard.output.tPerMonth')} min={1} error={err('output.good_t_month')} />
      <NumberAnswer label={t('wizard.output.days')} help={t('wizard.output.daysHelp')} value={s.output.operating_days}
        onChange={(v) => up('output', { operating_days: v })} fallback={DEFAULTS.operating_days} step={1} error={err('output.operating_days')} />
      <Drawer title={t('wizard.advanced')}>
        <p className="g-help">{t('wizard.priorsHelp')}</p>
        <NumberAnswer label={t('wizard.priors.melt')} value={p.melt_kwh_per_t_liquid} unit="kWh/t"
          onChange={(v) => up('priors', { melt_kwh_per_t_liquid: v })} fallback={DEFAULTS.melt_kwh_per_t_liquid} />
        <NumberAnswer label={t('wizard.priors.yield')} value={p.casting_yield} step={0.01}
          onChange={(v) => up('priors', { casting_yield: v })} fallback={DEFAULTS.casting_yield} />
        <NumberAnswer label={t('wizard.priors.base')} value={p.base_kwh_per_good_t} unit="kWh/t"
          onChange={(v) => up('priors', { base_kwh_per_good_t: v })} fallback={DEFAULTS.base_kwh_per_good_t} />
        <NumberAnswer label={t('wizard.priors.standby')} value={p.off_shift_kw} unit="kW"
          onChange={(v) => up('priors', { off_shift_kw: v })} fallback={DEFAULTS.off_shift_kw} />
      </Drawer>
    </>
  )
}

function Review({ s }: { s: WizardState }) {
  const { t, fmt } = useI18n()
  const form = toForm(s)
  const f = form.furnaces as { count: number; capacity_t: number; rated_kw?: number }
  const show = (v: unknown, unit = '') => (v === undefined || v === 'unknown' ? t('wizard.defaultUsed') : `${v}${unit}`)
  const rows: Array<[string, string]> = [
    [t('wizard.unit.name'), form.unit.name],
    [t('wizard.unit.tariff'), form.unit.tariff_id],
    [t('wizard.step.bill'), t(`wizard.bill.${s.bill.mode}`)],
    [t('wizard.furnaces.count'), `${f.count} x ${f.capacity_t} t`],
    [t('wizard.furnaces.kw'), show(f.rated_kw, ' kW')],
    [t('wizard.shop.shifts'), Array.isArray(form.shop_floor?.shifts) ? form.shop_floor.shifts.map((x) => fmt.span(x[0], x[1])).join(', ') : t('wizard.defaultUsed')],
    [t('wizard.output.tonnage'), `${form.output.good_t_month} ${t('wizard.output.tPerMonth')}`],
    [t('wizard.output.days'), show(form.output.operating_days)],
  ]
  return (
    <>
      <p className="g-help">{t('wizard.reviewHelp')}</p>
      <dl className="g-dl">
        {rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
    </>
  )
}

function Result({ unit, provenance, calibration, calError, billError, read, onOpen }: {
  unit: Unit; provenance: Provenance; calibration?: Calibration; calError?: unknown; billError?: unknown; read?: BillOut; onOpen: () => void
}) {
  const { t } = useI18n()
  const info = read?.record.read
  return (
    <Page title={t('wizard.doneTitle', { name: unit.name })} sub={t('wizard.doneSub')}>
      {billError !== undefined && <ErrorBox error={billError} />}
      {info && (
        <Card title={t('bill.reader.title')}>
          <ReadLabel read={info} verdict={{ status: info.status, accepted: info.verified, reason: info.verified ? 'paisa match' : 'line differs', fields: [], lines: [] }} />
          {!info.verified && <p className="g-warn">{t('bill.reader.keptOut')}</p>}
        </Card>
      )}
      {calibration && <CalibrationCard cal={calibration} />}
      {calError !== undefined && <Card title={t('unit.calibration')}><ErrorBox error={calError} /></Card>}
      {!calibration && calError === undefined && <Card title={t('unit.calibration')}><p>{t('wizard.noBillYet')}</p></Card>}
      <Card title={t('unit.whereFrom')}><ProvenanceList provenance={provenance} synthetic={unit.synthetic} /></Card>
      <div className="g-wizard-nav"><Button onClick={onOpen}>{t('wizard.openUnit')}</Button></div>
    </Page>
  )
}
