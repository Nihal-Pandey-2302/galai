import type { MouseEvent } from 'react'
import { ErrorBox, HowWeKnow, KCard, LeadCard, Loading, PageHeader, ProvChip, StatTile, StateChip, Tiles, unitName, useApi, useI18n, useLoad, useSession, useUnit, type Fmt, type T, type ViewProps } from '../../shell'
import { PairBars, TableView } from '../auditor/charts'
import { reasonText } from '../auditor/Benefit'
import { ownerCardOf, signed, type Benefit, type Savings } from '../auditor/lib'
import { OwnerSolarLine, recommended, useSolar } from '../auditor/Solar'
import { OwnerHeatsLine, lidsOf } from '../auditor/Heats'
import { OwnerPilotLine } from '../pilot/Pilot'
import '../auditor/row9.css'
import './owner.css'

/** The owner's monthly card (docs/PRODUCT.md 3.3): the answer first, the proof one tap away.
 *  Numbers: GET /units/{id}/savings (views.owner_card -> calibrate.savings) and, for a fleet unit,
 *  the fleet's benefit; the view formats and compares them and never works out a difference. */
export function OwnerCardView({ params, navigate }: ViewProps) {
  const { t, fmt, lang } = useI18n()
  const api = useApi()
  const { role } = useSession()
  const unit = useUnit(params.unit)
  const sav = useLoad(() => api.units.savings(params.unit), [api, params.unit])
  if (sav.error) return <ErrorBox error={sav.error} onRetry={sav.reload} />
  if (sav.loading || unit.loading) return <Loading />
  const c = ownerCardOf(sav.data)
  if (!c) return <ErrorBox error={new Error(t('owner.noCard'))} />
  const s = c.savings
  const b = c.benefit
  const month = new Date(`${s.month}-01T00:00`).toLocaleDateString({ en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN' }[lang], { month: 'long', year: 'numeric', numberingSystem: 'latn' })
  const lakh = (v: number) => signed(v / 1e5, (x) => fmt.lakh(x, 2))
  const name = unitName(t, unit.data?.fleet_key, unit.data?.name ?? c.unit)
  const go = (path: string) => (e: MouseEvent) => { e.preventDefault(); navigate(path) }
  const saved = s.saving_rs >= 0 ? t('owner.savedThisMonth') : t('owner.costMoreThisMonth')
  const ofBill = <>{t('owner.ofBill', { pct: fmt.pct(Math.abs(s.saving_pct)) })}{' '}
    {t('owner.range', { lo: lakh(s.saving_range_rs[0]), hi: lakh(s.saving_range_rs[1]) })}</>
  const measured = <>
    <p>{t('owner.how', { months: c.calibration.months })}</p>
    <p>{t('owner.confidence', { c: t(`owner.conf.${c.calibration.confidence}`) })}</p>
    <p>{t('owner.notNormalised')}</p>
  </>

  return (
    <section className="ow-page">
      <PageHeader title={b ? t('owner.titleBenefit') : t('owner.title', { month })} sub={name} chips={<ProvChip kind={c.marker} />}
        unitLine unitChip={c.marker === 'synthetic'} />

      {b
        ? <BenefitLead b={b} t={t} fmt={fmt} />
        : <LeadCard eyebrow={saved} figure={fmt.lakh(Math.abs(s.saving_rs) / 1e5, 2)} sentence={ofBill} how={measured} />}

      <KCard title={t('owner.actionTitle')}>
        <p className="ow-action">{actionText(s, t, fmt)}</p>
        {/* the page header already says synthetic; a real unit's line keeps its "measured" chip */}
        <OwnerHeatsLine unit={params.unit} lids={lidsOf(unit.data?.profile)} marker={c.marker !== 'synthetic'} />
      </KCard>

      <KCard title={t('owner.compareTitle')} chips={<ProvChip kind={c.marker} />}>
        <Tiles>
          <VsTile label={t('owner.rsT')} now={s.rs_t.actual} usual={s.rs_t.baseline} show={(v) => fmt.rs(v)} t={t} />
          <VsTile label={t('owner.billedKva')} now={s.billing_demand_kva.actual} usual={s.billing_demand_kva.baseline} show={(v) => fmt.num(v)} t={t} />
          <VsTile label={t('owner.kwhT')} now={s.kwh_t.actual} usual={s.kwh_t.baseline} show={(v) => fmt.num(v)} t={t}
            note={t('owner.norm', { lo: fmt.num(c.benchmark.kwh_per_good_t.low), hi: fmt.num(c.benchmark.kwh_per_good_t.high) })} />
          <VsTile label={t('owner.tco2T')} now={s.tco2_t.actual} usual={s.tco2_t.baseline} show={(v) => fmt.num(v, 3)} t={t} />
        </Tiles>
        <p className="ow-muted">{t('owner.goodTonnes', { t: fmt.t(s.tonnage) })}</p>
        {b ? (
          // the fleet figure leads; this one month is an example of it, folded with its notes
          <HowWeKnow summary={t('owner.exampleTitle', { month })}>
            <p className="ow-month"><b>{fmt.lakh(Math.abs(s.saving_rs) / 1e5, 2)}</b> {saved}</p>
            <p>{ofBill}</p>
            <p className="ow-muted">{t('owner.exampleNote')}</p>
            <p className="ow-muted">{t('owner.exampleBasis', { months: c.calibration.months })}</p>
            {c.marker === 'synthetic' && <p className="ow-muted">{t('owner.simulated')}</p>}
            <OwnerPilotLine fleetKey={unit.data?.fleet_key} onOpen={() => navigate('/pilot')} />
          </HowWeKnow>
        ) : (
          <>
            {c.marker === 'synthetic' && <p className="ow-muted">{t('owner.simulated')}</p>}
            <OwnerPilotLine fleetKey={unit.data?.fleet_key} onOpen={() => navigate('/pilot')} />
          </>
        )}
      </KCard>

      <ZonesCard s={s} t={t} fmt={fmt} />

      <SolarRow tariffId={unit.data?.tariff_id} />

      {b && <HowWeKnow summary={t('owner.howTitle')}>{measured}</HowWeKnow>}

      <nav className="r9-links no-print">
        {/* the workbench is the auditor's; an owner gets the savings check beside it only */}
        {role === 'auditor' && <a href={`#/u/${params.unit}/workbench`} onClick={go(`/u/${params.unit}/workbench`)}>{t('owner.toWorkbench')}</a>}
        <a href={`#/u/${params.unit}/mv`} onClick={go(`/u/${params.unit}/mv`)}>{t('app.nav.mv')}</a>
      </nav>
    </section>
  )
}

/** The fleet's figure for this unit, the reading it is (rule 7: the `savings` reason's own reading)
 *  and its fit; behind it, the benefit card's text with its keys unchanged. */
function BenefitLead({ b, t, fmt }: { b: Benefit; t: T; fmt: Fmt }) {
  const savings = b.reasons.find((r) => r.code === 'savings')
  const sentence = savings
    ? t('owner.lead.reading', { when: t(`auditor.benefit.when.${savings.params.reading}`) })
    : t('auditor.benefit.basis')
  const tone = b.level === 'good' ? 'ok' : b.level === 'low' ? 'warn' : 'neutral'
  return (
    <LeadCard eyebrow={t('auditor.benefit.headline')} figure={spct(b.bill_saving_pct, fmt)} sentence={sentence}
      chips={<StateChip tone={tone}>{t(`auditor.benefit.level.${b.level}`)}</StateChip>}
      how={<>
        <p>{t('auditor.benefit.energyLine', { v: spct(b.energy_saving_pct, fmt) })} {t('auditor.benefit.source')}</p>
        <ul>{b.reasons.map((r, i) => <li key={i}>{reasonText(r, t, fmt)}</li>)}</ul>
        <p>{t('auditor.benefit.basis')}</p>
      </>} />
  )
}

/** A month's figure against the usual pattern: both values from the data and a mark from comparing them.
 *  Lower is green; higher stays in normal ink, since a small rise in kWh or CO2 per tonne is the explained
 *  cost of holding metal, not an alarm. Equal at the shown precision reads as no change. */
function VsTile({ label, now, usual, show, note, t }: {
  label: string; now: number; usual: number; show: (v: number) => string; note?: string; t: T
}) {
  const a = show(now), u = show(usual)
  const direction = a === u ? 'flat' : now < usual ? 'down' : 'up'
  return <StatTile label={label} value={a} direction={direction} good={direction === 'down' ? true : undefined}
    vs={t('owner.baselineWas', { v: u.replace(/ /g, '\u00a0') })} note={note} />   // the figure never splits across lines
}

function ZonesCard({ s, t, fmt }: { s: Savings; t: T; fmt: Fmt }) {
  const zones = Object.keys(s.zones)
  return (
    <KCard title={t('owner.zonesTitle')}>
      <p className="ow-sub">{t('owner.zonesSub')}</p>
      <PairBars
        cats={zones.map((z) => ({ key: z, label: zoneLabel(z, t), sub: s.zones[z].hours }))}
        series={[
          { key: 'base', label: t('owner.baseline'), values: Object.fromEntries(zones.map((z) => [z, s.zones[z].baseline_pct])) },
          { key: 'galai', label: t('owner.thisMonth'), values: Object.fromEntries(zones.map((z) => [z, s.zones[z].actual_pct])) },
        ]}
        fmt={(v) => fmt.pct(v, 0)}
      />
      <TableView label={t('owner.table')} head={[t('owner.zone'), t('owner.baseline'), t('owner.thisMonth'), t('owner.change')]}
        rows={zones.map((z) => [`${zoneLabel(z, t)} · ${s.zones[z].hours}`, fmt.pct(s.zones[z].baseline_pct), fmt.pct(s.zones[z].actual_pct),
          t('owner.pointsChange', { v: `${s.zones[z].shift_pp >= 0 ? '+' : '−'}${fmt.num(Math.abs(s.zones[z].shift_pp), 1)}` })])} />
    </KCard>
  )
}

/** Rooftop solar as one row (what the panels would add, and the payback); the present sentence opens under it,
 *  and on paper. */
function SolarRow({ tariffId }: { tariffId?: string | null }) {
  const { t, fmt } = useI18n()
  const { block } = useSolar(tariffId)
  const rec = block ? recommended(block, 'btm_zero_export') : undefined
  if (!block || !rec) return null
  const pv = rec.attribution_lakh.rooftop_pv
  const payback = rec.invest.payback_yr == null ? t('auditor.solar.noPayback') : t('auditor.solar.years', { v: fmt.num(rec.invest.payback_yr, 1) })
  return (
    <section className="k-card ow-solar">
      <p className="ow-solar-head">{t('owner.solar.row', { pv: pv < 0 ? `−${fmt.lakh(-pv)}` : fmt.lakh(pv) })}</p>
      <p className="ow-solar-sub">{t('owner.solar.rowSub', { kwp: fmt.num(rec.kwp), payback })} <ProvChip kind="model" /></p>
      <HowWeKnow><OwnerSolarLine tariffId={tariffId} /></HowWeKnow>
    </section>
  )
}

/** A saving that can be negative: "−0.7%", never "-0.7%". */
const spct = (v: number, fmt: Fmt) => (v < 0 ? `−${fmt.pct(-v)}` : fmt.pct(v))

/** Zone letters (MSEDCL A-D) stay as printed on the bill; named zones are translated. */
function zoneLabel(z: string, t: T) {
  return z.length === 1 ? t('owner.zoneLetter', { z }) : t(`owner.zoneName.${z}`)
}

/** The action from its code and params (calibrate._action); the English text is the fallback. */
function actionText(s: Savings, t: T, fmt: Fmt) {
  const a = s.action
  const p = a.params ?? {}
  switch (a.code) {
    case 'peak':
      return t('owner.act.peak', { kva: fmt.num(Number(p.billing_demand_kva)) })
    case 'move_heats':
      return t('owner.act.move', {
        dear: zoneLabel(String(p.dear_zone), t), dearHours: String(p.dear_hours), pct: fmt.num(Number(p.dear_pct)),
        cheap: zoneLabel(String(p.cheap_zone), t), cheapHours: String(p.cheap_hours),
      })
    case 'contract_demand':
      return t('owner.act.cd', {
        floor: fmt.num(Number(p.floor_pct)), cd: fmt.num(Number(p.contract_demand_kva)), md: fmt.num(Number(p.md_kva)),
        newCd: fmt.num(Number(p.new_contract_demand_kva)), rs: fmt.rs(Number(p.rs_month_before_duty)),
      })
    case 'keep':
      return t('owner.act.keep')
    default:
      return a.text
  }
}
