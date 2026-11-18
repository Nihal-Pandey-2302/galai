// The simulated pilot (P17, docs/PRODUCT.md 7.9): 30 days as usual, then 30 with Galai,
// per synthetic unit, by how many prompts the supervisor follows, with 95% intervals.
// Numbers: GET /pilot (pilot_api.summary of data/pilot.json; the static demo's
// pilot.json). Nothing is computed here; the headline is the one the API names by its
// fixed rule, never the largest number.
import { ErrorBox, HowWeKnow, KCard, Loading, Marker, PageHeader, ProvChip, StateChip, shortName, unitName, useApi, useI18n, useLoad, type Fmt, type T, type ViewProps } from '../../shell'
import { IntervalRows } from '../auditor/charts'
import { signed } from '../auditor/lib'
import '../auditor/row9.css'
import './pilot.css'
import { usePrintOpen } from './printOpen'

export type Level = '0' | '0.4' | '0.6' | '0.8'
export type Metric = 'rs_t' | 'kwh_t' | 'tco2_t'
const METRICS: Metric[] = ['rs_t', 'kwh_t', 'tco2_t']

/** One metric at one level; any field the pilot file does not carry is null (never derived). */
export interface Change {
  before: number | null
  after: number | null
  change_pct: number | null
  ci95_low_pct: number | null
  ci95_high_pct: number | null
  excludes_zero: boolean | null
}
export interface Arm extends Record<Metric, Change> {
  throughput: { before_t_day: number | null; after_t_day: number | null; change_pct: number | null }
  replans_per_day: number | null
  replans_ok_share: number | null
}
export interface PilotUnit {
  unit: string
  standing_plan: { proven?: boolean; heats?: number } | null
  guard_wait_min: number
  prompted: Record<string, string[]> | null
  results: Partial<Record<Level, Arm>>
  headline: { level: Level; metric: Metric; change_pct?: number | null; ci95_low_pct?: number | null; ci95_high_pct?: number | null; excludes_zero?: boolean | null }
}
export interface PilotRecord {
  status: 'ok' | 'not_computed'
  synthetic: boolean
  design?: { observe_days: number | null; galai_days: number | null; levels: Level[]; seeds: number[] | null; guard_wait_min: number | null; headline_rule: string }
  units: Record<string, PilotUnit>
}

export function usePilot() {
  const api = useApi()
  return useLoad(() => api.pilot() as Promise<unknown> as Promise<PilotRecord>, [api])
}

/** A change: "−4.0%" with a true minus, "+0.9%"; two decimals where one would read as zero ("−0.04%",
 *  never "−0.0%" on an interval that clears zero); '-' when the file has no value. */
const pctOf = (fmt: Fmt, v: number | null | undefined) => {
  if (v == null) return '-'
  const d = v !== 0 && Math.abs(v) < 0.05 ? 2 : 1
  return v > 0 ? `+${fmt.pct(v, d)}` : signed(v, (x) => fmt.pct(x, d))
}
const ciOf = (fmt: Fmt, lo: number | null | undefined, hi: number | null | undefined) =>
  lo == null || hi == null ? '-' : fmt.span(pctOf(fmt, lo), pctOf(fmt, hi))

export const levelName = (t: T, fmt: Fmt, lv: Level) => (lv === '0' ? t('pilot.level0') : t('pilot.level', { pct: fmt.num(100 * Number(lv)) }))

export function PilotView(_: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const p = usePilot()
  const fleet = useLoad(() => api.fleet() as Promise<unknown> as Promise<{ units?: Record<string, { name: string }> }>, [api])
  if (p.error) return <ErrorBox error={p.error} onRetry={p.reload} />
  if (p.loading || fleet.loading) return <Loading />
  const r = p.data!
  const name = (k: string) => shortName(unitName(t, k, fleet.data?.units?.[k]?.name ?? k))
  if (r.status !== 'ok' || !r.design) {
    return (
      <section className="pl-page">
        <PageHeader title={t('pilot.title')} chips={<ProvChip kind="synthetic" />} />
        <KCard><p className="pl-muted">{t('pilot.notComputed')}</p></KCard>
      </section>
    )
  }
  const d = r.design
  const units = Object.entries(r.units)
  const head = units.filter(([, u]) => u.headline.change_pct != null && u.headline.ci95_low_pct != null && u.headline.ci95_high_pct != null)
  const hl = units[0]?.[1].headline
  const headTitle = hl ? t('pilot.headTitle', { metric: t(`pilot.metric.${hl.metric}`), level: levelName(t, fmt, hl.level) }) : ''
  return (
    <section className="pl-page">
      <PageHeader title={t('pilot.title')}
        sub={t('pilot.sub', { obs: fmt.num(d.observe_days ?? 0), galai: fmt.num(d.galai_days ?? 0), n: fmt.num(units.length) })}
        chips={<><ProvChip kind="model" /> <ProvChip kind="synthetic" /></>} />

      {hl && (
        <KCard title={headTitle}>
          <p className="pl-sub">{t('pilot.headSub')}</p>
          <div className="pl-plot">
            <IntervalRows zeroLabel={t('pilot.zero')} fmt={(v) => pctOf(fmt, v)} label={headTitle}
              rows={head.map(([k, u]) => ({
                label: name(k), mid: u.headline.change_pct!, lo: u.headline.ci95_low_pct!, hi: u.headline.ci95_high_pct!,
                title: `${name(k)}: ${pctOf(fmt, u.headline.change_pct)} (${t('pilot.ci', { range: ciOf(fmt, u.headline.ci95_low_pct, u.headline.ci95_high_pct) })})`,
              }))} />
          </div>
          <p className="pl-muted">{t('pilot.rule', { metric: t(`pilot.metric.${hl.metric}`), level: levelName(t, fmt, hl.level) })}</p>
          <p className="pl-muted">{t('pilot.sign')}</p>
          <HowWeKnow summary={t('pilot.howTitle')}>
            <p>{t('pilot.how', { obs: fmt.num(d.observe_days ?? 0), galai: fmt.num(d.galai_days ?? 0), seeds: fmt.num(d.seeds?.length ?? 0) })}</p>
            <p>{t('pilot.levels')}</p>
            <p>{t('pilot.stats')}</p>
            <p>{t('pilot.guard', { min: fmt.num(d.guard_wait_min ?? 0) })}</p>
          </HowWeKnow>
        </KCard>
      )}

      <div className="pl-units">
        {units.map(([k, u]) => <UnitPilot key={k} name={name(k)} u={u} levels={d.levels} t={t} fmt={fmt} />)}
      </div>
    </section>
  )
}

/** One unit, folded: the summary is its headline row (change, interval, clear of zero or not); the table of every
 *  level, the before and after, the prompts and the day plan open under it. */
function UnitPilot({ name, u, levels, t, fmt }: { name: string; u: PilotUnit; levels: Level[]; t: T; fmt: Fmt }) {
  const causes = [...new Set(Object.values(u.prompted ?? {}).flat())]
  const h = u.results[u.headline.level]
  const ref = usePrintOpen()
  return (
    <details className="k-card pl-unit" ref={ref}>
      <summary>
        <span className="pl-unit-name">{name}</span>
        <span className="pl-unit-head">
          <b className="pl-nw">{pctOf(fmt, u.headline.change_pct)}</b>{' '}
          <span className="pl-nw pl-ci">({t('pilot.ci', { range: ciOf(fmt, u.headline.ci95_low_pct, u.headline.ci95_high_pct) })})</span>{' '}
          <StateChip tone={u.headline.excludes_zero ? 'ok' : 'warn'}>{t(u.headline.excludes_zero ? 'pilot.clear' : 'pilot.notClear')}</StateChip>
        </span>
      </summary>
      {h && (
        <p className="pl-sub">{t('pilot.beforeAfter', {
          level: levelName(t, fmt, u.headline.level),
          before: h.rs_t.before == null ? '-' : fmt.rsT(h.rs_t.before), after: h.rs_t.after == null ? '-' : fmt.rsT(h.rs_t.after),
        })}</p>
      )}
      <div className="r9-scroll" tabIndex={0} role="region" aria-label={name}>
        <table>
          <thead>
            <tr>
              <th>{t('pilot.colLevel')}</th>
              {METRICS.map((m) => <th key={m} className="r">{t(`pilot.metric.${m}`)}</th>)}
              <th className="r">{t('pilot.colTonnes')}</th>
              <th className="r">{t('pilot.colReplans')}</th>
            </tr>
          </thead>
          <tbody>
            {levels.filter((lv) => u.results[lv]).map((lv) => {
              const a = u.results[lv]!
              return (
                <tr key={lv}>
                  <td>{levelName(t, fmt, lv)}</td>
                  {METRICS.map((m) => (
                    <td key={m} className="r">{pctOf(fmt, a[m].change_pct)}<br /><span className="r9-muted">{ciOf(fmt, a[m].ci95_low_pct, a[m].ci95_high_pct)}</span></td>
                  ))}
                  <td className="r">{pctOf(fmt, a.throughput.change_pct)}</td>
                  <td className="r">{a.replans_per_day == null ? '-' : fmt.num(a.replans_per_day, 1)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="pl-muted">{t('pilot.tableNote')}</p>
      {causes.length > 0 && <p className="pl-muted">{t('pilot.prompted', { causes: causes.map((c) => t(`auditor.heats.cause.${c}`)).join(', ') })}</p>}
      {u.standing_plan?.heats != null && (
        <p className="r9-src">{t(u.standing_plan.proven ? 'pilot.planProven' : 'pilot.planUnproven', { n: fmt.num(u.standing_plan.heats) })}</p>
      )}
    </details>
  )
}

/** The owner's card: one line from the pilot of this synthetic unit, the pre-chosen headline only. */
export function OwnerPilotLine({ fleetKey, onOpen }: { fleetKey?: string | null; onOpen: () => void }) {
  const { t, fmt } = useI18n()
  const p = usePilot()
  const u = fleetKey && p.data?.status === 'ok' ? p.data.units[fleetKey] : undefined
  const h = u?.headline
  if (!h || h.change_pct == null) return null
  return (
    <p className="r9-owner-heats">
      {t('pilot.ownerLine', {
        level: levelName(t, fmt, h.level), metric: t(`pilot.metric.${h.metric}`), v: pctOf(fmt, h.change_pct),
        range: ciOf(fmt, h.ci95_low_pct, h.ci95_high_pct),
      })}{' '}
      <Marker kind="synthetic" />{' '}
      <a href="#/pilot" onClick={(e) => { e.preventDefault(); onOpen() }}>{t('pilot.ownerLink')}</a>
    </p>
  )
}
