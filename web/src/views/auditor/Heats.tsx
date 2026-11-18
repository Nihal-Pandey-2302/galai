// Measured heats (P10): what each heat really drew, from the meter and the heat log
// (GET /units/{id}/heats, heats.analyse): the month so far against what the furnaces
// should use, where the extra kWh go by cause, and the day's heats with the abnormal
// ones flagged. Nothing is computed here; causes, flags and confidences are codes the
// locale files name.
import { Drawer, Marker, StateChip, useApi, useI18n, useLoad, type Fmt, type T } from '../../shell'
import { Box, type FoldAt } from './Fold'
import { heatScale } from './lib'

export type Cause = 'cold_start' | 'holding' | 'part_power' | 'slow_charge' | 'overshoot' | 'lid_open'
type Conf = 'high' | 'medium' | 'low'

export interface MeasuredHeat {
  heat_id: string
  furnace: string
  grade: string
  tonnes: number
  times: { switch_on: string; start: string; melt_end: string; tap: string }
  minutes: { cold_reheat: number; melt: number; holding: number; total: number }
  kwh_per_t: number
  expected_kwh_per_t: number
  causes: Array<{ cause: Cause; kwh: number; kwh_per_t: number; confidence: Conf }>
  flags: Array<'abnormal'>
  likely_cause: Cause | null
  quality: Conf
}

export interface HeatsRecord {
  /** 'no_heat_data': nothing stored for the unit (or for that date or month); the other fields are empty */
  status: 'ok' | 'no_heat_data'
  reason?: string
  synthetic?: boolean
  date: string | null
  month: string
  meter: 'site' | 'furnace' | null
  meter_min: number | null
  log_fields: Array<'lid' | 'tap_temp_c'>
  heats: MeasuredHeat[]
  heats_day: { heats: number; abnormal: number; kwh_per_t: number; expected_kwh_per_t: number } | null
  month_summary: {
    heats: number; kwh_per_t: number; kwh_per_t_p10: number; kwh_per_t_p90: number; expected_kwh_per_t: number
    avoidable_kwh_per_t: Partial<Record<Cause, number>>; unexplained_kwh_per_t: number
  } | null
  trend: { kwh_per_t: { previous: number; current: number; change: number } } | null
  thresholds: { source?: string } | null
  fitted_on: { from: string; to: string; heats: number } | null
  sources: { expected_kwh_per_t?: Record<string, string>; thresholds?: string }
}

/** Furnace id -> has a lid, from the unit's profile: "lid open" means the top was open on a furnace with none */
export type LidMap = Record<string, boolean>
export function lidsOf(profile: unknown): LidMap {
  const fs = (profile as { furnaces?: Array<{ id: string; has_lid?: boolean }> } | null | undefined)?.furnaces ?? []
  return Object.fromEntries(fs.map((f) => [f.id, !!f.has_lid]))
}

type Lid = 'lid' | 'nolid' | 'mixed'
/** Whether the unit's furnaces have lids: 'lid' (all), 'nolid' (none), 'mixed' */
export const lidOf = (lids: LidMap, furnace?: string): Lid => {
  if (furnace !== undefined) return (lids[furnace] ?? true) ? 'lid' : 'nolid'
  const v = Object.values(lids)
  return v.every(Boolean) ? 'lid' : v.some(Boolean) ? 'mixed' : 'nolid'
}

/** lid_open on a furnace with no lid means its top was open while melting (heats.py) */
export function causeName(t: T, c: Cause, lid: Lid = 'lid'): string {
  return c === 'lid_open' && lid !== 'lid' ? t(`auditor.heats.cause.lid_open_${lid}`) : t(`auditor.heats.cause.${c}`)
}

/** The month's causes, largest first (display order only). */
export function causesByWeight(m: NonNullable<HeatsRecord['month_summary']>): Array<[Cause, number]> {
  return (Object.entries(m.avoidable_kwh_per_t) as Array<[Cause, number]>).sort((a, b) => b[1] - a[1])
}

export function useHeats(unit: string) {
  const api = useApi()
  return useLoad(() => api.units.heats(unit) as Promise<unknown> as Promise<HeatsRecord>, [api, unit])
}

export function MeasuredHeats({ unit, lids, fold }: { unit: string; lids: LidMap; fold?: FoldAt }) {
  const { t, fmt } = useI18n()
  const h = useHeats(unit)
  if (h.loading) return null
  if (h.error || !h.data || h.data.status === 'no_heat_data') {
    return <Box fold={fold} title={t('auditor.heats.title')} line={t('auditor.heats.noData')}><p className="r9-muted">{t('auditor.heats.noData')}</p></Box>
  }
  const r = h.data
  const m = r.month_summary
  const [top] = m ? causesByWeight(m) : []
  const list = r.date && r.heats_day && (
    <ul className="r9-heats">
      {r.heats.map((x) => (
        <li key={x.heat_id} className={x.flags.includes('abnormal') ? 'r9-heat-flagged' : undefined}>
          <details>
            <summary>
              <span className="r9-heat-id">{t('auditor.heats.heatLine', { id: x.heat_id, f: x.furnace, range: fmt.span(fmt.time(x.times.start), fmt.time(x.times.tap)) })}</span>
              <span>{t('auditor.heats.heatKwh', { v: fmt.num(x.kwh_per_t), e: fmt.num(x.expected_kwh_per_t) })}</span>
              {x.flags.includes('abnormal') && <span className="r9-flag">{t('auditor.heats.abnormal')}</span>}
              {x.likely_cause && <span className="r9-muted">{t('auditor.heats.likely', { cause: causeName(t, x.likely_cause, lidOf(lids, x.furnace)) })}</span>}
            </summary>
            <p className="r9-muted">{t('auditor.heats.minutes', { cold: fmt.num(x.minutes.cold_reheat), melt: fmt.num(x.minutes.melt), hold: fmt.num(x.minutes.holding) })}</p>
            {x.causes.length > 0 && (
              <ul className="r9-causes">
                {x.causes.map((c) => (
                  <li key={c.cause}><span>{causeName(t, c.cause, lidOf(lids, x.furnace))} <span className="r9-muted">({t(`auditor.heats.conf.${c.confidence}`)})</span></span><b>{fmt.kwh(c.kwh)}</b></li>
                ))}
              </ul>
            )}
          </details>
        </li>
      ))}
    </ul>
  )
  return (
    <Box fold={fold} title={t('auditor.heats.title')} prov={r.synthetic ? 'synthetic' : 'measured'}
      line={m && <>{t('owner.heats.line', { v: fmt.num(m.kwh_per_t), e: fmt.num(m.expected_kwh_per_t) })}
        {top && <> {t('owner.heats.top', { cause: causeName(t, top[0], lidOf(lids)), v: fmt.num(top[1], 1) })}</>}</>}
      state={r.heats_day && r.heats_day.abnormal > 0 && <StateChip tone="warn">{t('auditor.heats.flaggedChip', { flagged: fmt.num(r.heats_day.abnormal), n: fmt.num(r.heats_day.heats) })}</StateChip>}>
      <p className="r9-muted">{t('auditor.heats.lead', {
        meter: t(`auditor.heats.meter.${r.meter ?? 'site'}`), min: fmt.num(r.meter_min ?? 0),
        fields: r.log_fields.length ? r.log_fields.map((f) => t(`auditor.heats.field.${f}`)).join(', ') : t('auditor.heats.field.none'),
      })}</p>
      {m && (
        <>
          <h3 className="g-h3 r9-subhead">{t('auditor.heats.monthTitle', { month: r.month, n: fmt.num(m.heats) })}</h3>
          <div className="r9-tiles">
            <div className="r9-tile">
              <div className="k">{t('auditor.heats.kwhT')}</div>
              <div className="v">{fmt.num(m.kwh_per_t)}</div>
              <div className="s">{t('auditor.heats.expected', { v: fmt.num(m.expected_kwh_per_t) })}</div>
              <div className="s">{t('auditor.heats.spread', { range: fmt.range(m.kwh_per_t_p10, m.kwh_per_t_p90) })}</div>
            </div>
            <div className="r9-tile">
              <div className="k">{t('auditor.heats.trend')}</div>
              <div className="v">{r.trend ? signedNum(fmt, r.trend.kwh_per_t.change) : '-'}</div>
              <div className="s">{r.trend ? t('auditor.heats.trendSub', { v: fmt.num(r.trend.kwh_per_t.previous) }) : t('auditor.heats.noTrend')}</div>
            </div>
          </div>
          <h3 className="g-h3 r9-subhead">{t('auditor.heats.causesTitle')}</h3>
          <ul className="r9-causes">
            {causesByWeight(m).map(([c, v]) => (
              <li key={c}><span>{causeName(t, c, lidOf(lids))}</span><b>{fmt.num(v, 1)}</b></li>
            ))}
            <li className="r9-unexplained"><span>{t('auditor.heats.unexplained')}</span><b>{fmt.num(m.unexplained_kwh_per_t, 1)}</b></li>
          </ul>
          <p className="r9-src">{t('auditor.heats.unitNote')}</p>
        </>
      )}
      {r.date && r.heats_day && (
        <>
          <h3 className="g-h3 r9-subhead">{t('auditor.heats.dayTitle', { date: r.date, n: fmt.num(r.heats_day.heats), flagged: fmt.num(r.heats_day.abnormal) })}</h3>
          {fold ? <><HeatBars heats={r.heats} t={t} fmt={fmt} /><Drawer title={t('auditor.table')}>{list}</Drawer></> : list}
        </>
      )}
      <details className="g-details">
        <summary>{t('auditor.heats.sources')}</summary>
        {r.thresholds?.source && <p className="r9-src">{t('auditor.heats.thresholds', { src: r.thresholds.source })}</p>}
        {Object.entries(r.sources.expected_kwh_per_t ?? {}).map(([g, s]) => <p key={g} className="r9-src">{t('auditor.heats.expectedSrc', { grade: g, src: s })}</p>)}
        {r.fitted_on && <p className="r9-src">{t('auditor.heats.fitted', { n: fmt.num(r.fitted_on.heats), range: fmt.span(r.fitted_on.from, r.fitted_on.to) })}</p>}
      </details>
    </Box>
  )
}

/** A bar per heat: kWh per tonne melted, with a tick where the heat should have come in. The bars only place the
 *  data's own figures. Every row shares one grid (heat, track, value, chip), so the tracks have one width and one
 *  scale whether or not a row carries the "flagged" chip. Flagged heats are drawn in the warning colour. */
function HeatBars({ heats, t, fmt }: { heats: MeasuredHeat[]; t: T; fmt: Fmt }) {
  const pct = heatScale(heats)
  const at = (v: number) => `${pct(v)}%`
  return (
    <ul className="r9-hbars">
      {heats.map((x) => {
        const flagged = x.flags.includes('abnormal')
        return (
          <li key={x.heat_id} className={flagged ? 'r9-hbar-flagged' : undefined}>
            <span className="r9-hbar-id">{x.heat_id}</span>
            <span className="r9-hbar-track" aria-hidden="true">
              <i style={{ width: at(x.kwh_per_t) }} />
              <s style={{ left: at(x.expected_kwh_per_t) }} />
            </span>
            <span className="r9-hbar-note">
              <span className="r9-hbar-val">{t('auditor.heats.heatKwh', { v: fmt.num(x.kwh_per_t), e: fmt.num(x.expected_kwh_per_t) })}</span>
              <span className="r9-hbar-chip">{flagged && <StateChip tone="warn">{t('auditor.heats.abnormal')}</StateChip>}</span>
            </span>
          </li>
        )
      })}
    </ul>
  )
}

function signedNum(fmt: Fmt, v: number): string {
  return `${v > 0 ? '+' : v < 0 ? '−' : ''}${fmt.num(Math.abs(v), 1)}`
}

/** One line for the owner's monthly card: this month's kWh per tonne melted, and the largest avoidable cause. */
export function OwnerHeatsLine({ unit, lids, marker = true }: { unit: string; lids: LidMap; marker?: boolean }) {
  const { t, fmt } = useI18n()
  const h = useHeats(unit)
  const m = h.data && h.data.status !== 'no_heat_data' ? h.data.month_summary : null
  if (!m) return null
  const [top] = causesByWeight(m)
  return (
    <p className="r9-owner-heats">
      {t('owner.heats.line', { v: fmt.num(m.kwh_per_t), e: fmt.num(m.expected_kwh_per_t) })}
      {top && <> {t('owner.heats.top', { cause: causeName(t, top[0], lidOf(lids)), v: fmt.num(top[1], 1) })}</>}
      {marker && <>{' '}<Marker kind={h.data?.synthetic ? 'synthetic' : 'measured'} /></>}
    </p>
  )
}
