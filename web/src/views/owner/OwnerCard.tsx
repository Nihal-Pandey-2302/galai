import { Card, ErrorBox, Loading, Marker, Page, unitName, useApi, useI18n, useLoad, useSession, useUnit, type Fmt, type T, type ViewProps } from '../../shell'
import { PairBars, TableView } from '../auditor/charts'
import { BenefitCard } from '../auditor/Benefit'
import { ownerCardOf, signed, type Savings } from '../auditor/lib'
import { OwnerSolarLine } from '../auditor/Solar'
import { OwnerHeatsLine, lidsOf } from '../auditor/Heats'
import { OwnerPilotLine } from '../pilot/Pilot'
import '../auditor/row9.css'

/** The owner's monthly card (docs/PRODUCT.md 3.3): this bill against the unit's own
 *  calibrated baseline, one recommended action. Numbers: GET /units/{id}/savings
 *  (views.owner_card -> calibrate.savings); the view only formats them. */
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
  const zones = Object.keys(s.zones)
  const month = new Date(`${s.month}-01T00:00`).toLocaleDateString({ en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN' }[lang], { month: 'long', year: 'numeric', numberingSystem: 'latn' })
  const lakh = (v: number) => signed(v / 1e5, (x) => fmt.lakh(x, 2))
  const name = unitName(t, unit.data?.fleet_key, unit.data?.name ?? c.unit)
  return (
    <Page title={c.benefit ? t('owner.titleBenefit') : t('owner.title', { month })}
      sub={<>{name} <Marker kind={c.marker} /></>}>
      <div className="r9">
        {c.benefit && <BenefitCard b={c.benefit} t={t} fmt={fmt} />}

        <Card tone={c.benefit ? undefined : 'galai'} title={c.benefit ? t('owner.exampleTitle', { month }) : undefined}>
          <div className="r9-muted">{s.saving_rs >= 0 ? t('owner.savedThisMonth') : t('owner.costMoreThisMonth')}</div>
          <div className={c.benefit ? 'r9-big' : 'r9-hero'}>{fmt.lakh(Math.abs(s.saving_rs) / 1e5, 2)}</div>
          <p className="r9-sub">
            {t('owner.ofBill', { pct: fmt.pct(Math.abs(s.saving_pct)) })}{' '}
            {t('owner.range', { lo: lakh(s.saving_range_rs[0]), hi: lakh(s.saving_range_rs[1]) })}
          </p>
          {c.benefit && <p className="r9-muted">{t('owner.exampleNote')}</p>}   {/* why this month differs from the fleet figure above */}
          {c.benefit && <p className="r9-muted">{t('owner.exampleBasis', { months: c.calibration.months })}</p>}   {/* its comparator, beside the M&V report's */}
          {c.marker === 'synthetic' && <p className="r9-muted">{t('owner.simulated')}</p>}
          <OwnerPilotLine fleetKey={unit.data?.fleet_key} onOpen={() => navigate('/pilot')} />
        </Card>

        <Card title={t('owner.actionTitle')}>
          <p className="r9-action">{actionText(s, t, fmt)}</p>
          <OwnerHeatsLine unit={params.unit} lids={lidsOf(unit.data?.profile)} />
        </Card>

        <Card title={t('owner.compareTitle')}>
          <div className="r9-tiles">
            <Tile k={t('owner.rsT')} v={fmt.rs(s.rs_t.actual)} s={t('owner.baselineWas', { v: fmt.rs(s.rs_t.baseline) })} />
            <Tile k={t('owner.kwhT')} v={fmt.num(s.kwh_t.actual)}
              s={t('owner.norm', { lo: fmt.num(c.benchmark.kwh_per_good_t.low), hi: fmt.num(c.benchmark.kwh_per_good_t.high) })} />
            <Tile k={t('owner.tco2T')} v={fmt.num(s.tco2_t.actual, 3)} s={t('owner.baselineWas', { v: fmt.num(s.tco2_t.baseline, 3) })} />
            <Tile k={t('owner.billedKva')} v={fmt.num(s.billing_demand_kva.actual)} s={t('owner.baselineWas', { v: fmt.num(s.billing_demand_kva.baseline) })} />
          </div>
          <p className="r9-muted">{t('owner.goodTonnes', { t: fmt.t(s.tonnage) })}</p>
          <OwnerSolarLine tariffId={unit.data?.tariff_id} />
        </Card>

        <Card title={t('owner.zonesTitle')}>
          <p className="r9-sub">{t('owner.zonesSub')}</p>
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
        </Card>

        <details className="r9-details">
          <summary>{t('owner.howTitle')}</summary>
          <p>{t('owner.how', { months: c.calibration.months })}</p>
          <p>{t('owner.confidence', { c: t(`owner.conf.${c.calibration.confidence}`) })}</p>
          <p className="r9-muted">{t('owner.notNormalised')}</p>
        </details>

        <nav className="r9-links">
          {/* the workbench is the auditor's; an owner gets the savings check beside it only */}
          {role === 'auditor' && (
            <a href={`#/u/${params.unit}/workbench`} onClick={(e) => { e.preventDefault(); navigate(`/u/${params.unit}/workbench`) }}>{t('owner.toWorkbench')}</a>
          )}
          <a href={`#/u/${params.unit}/mv`} onClick={(e) => { e.preventDefault(); navigate(`/u/${params.unit}/mv`) }}>{t('app.nav.mv')}</a>
        </nav>
      </div>
    </Page>
  )
}

function Tile({ k, v, s }: { k: string; v: string; s?: string }) {
  return <div className="r9-tile"><div className="k">{k}</div><div className="v">{v}</div>{s && <div className="s">{s}</div>}</div>
}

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
