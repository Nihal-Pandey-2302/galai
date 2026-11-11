import { useEffect, useState } from 'react'
import { Marker, useI18n } from '../../shell'
import { api } from './api'
import type { DayPlan, HeatRecord, Heats } from './types'

const REFRESH_MS = 60_000

/** P10 for the supervisor: each tapped heat's energy against the furnace norm (the sourced nominal, never the
 *  calibrated profile) and its likely cause, newest first, and the day in one line. Every number is served (heats.analyse, flag, day_summary); the card only picks
 *  which to show. An open top on a furnace with no lid is said as such, not as the crew's fault. */
export function MeasuredHeats({ token, day }: { token: string | null; day: DayPlan }) {
  const { t, fmt } = useI18n()
  const [data, setData] = useState<Heats | null>(null)
  const [all, setAll] = useState(false)

  useEffect(() => {
    if (!token) return
    let gone = false
    const load = () => api.heats(token, day).then((d) => { if (!gone) setData(d) }, () => undefined)
    void load()
    const timer = setInterval(load, REFRESH_MS)
    return () => { gone = true; clearInterval(timer) }
  }, [token, day])

  // no meter data (404, or 200 {status: 'no_heat_data'}), or no heats that day
  if (!data?.heats?.length || !data.heats_day) return null
  const lids = new Map<string, boolean>(
    ((day.plan as unknown as { profile?: { furnaces?: { id: string; has_lid?: boolean }[] } }).profile?.furnaces ?? [])
      .map((f) => [f.id, !!f.has_lid]))
  const cause = (h: HeatRecord) => {
    const c = h.likely_cause
    if (!c) return ''
    const key = c === 'lid_open' && lids.get(h.furnace) === false ? 'lid_open_none' : c
    const text = t(`supervisor.measured.cause.${key}`)
    const conf = h.causes.find((x) => x.cause === c)?.confidence
    return t('supervisor.measured.likely', { cause: conf === 'low' ? t('supervisor.measured.lowConfidence', { cause: text }) : text })
  }
  const heats = [...data.heats].sort((a, b) => b.times.tap.localeCompare(a.times.tap))
  const shown = all ? heats : heats.slice(0, 3)
  const d = data.heats_day
  // the largest avoidable cause: a pick among served figures, not a sum
  const top = Object.entries(d.avoidable_kwh_by_cause).sort((a, b) => b[1] - a[1])[0]?.[0]
  const topText = top ? t(`supervisor.measured.cause.${top === 'lid_open' && [...lids.values()].every((v) => !v) ? 'lid_open_none' : top}`) : ''

  return (
    <section className="card sv-card sv-heats" aria-live="polite">
      <h2 className="sv-h">{t('supervisor.measured.title')} <Marker kind={data.sample || data.synthetic ? 'synthetic' : 'measured'} /></h2>
      <p className="sv-heats-day">
        {t('supervisor.measured.day', { kwh: fmt.num(d.kwh_per_t), plan: fmt.num(d.expected_kwh_per_t) })}
        {d.avoidable_kwh >= 1 && <> {t('supervisor.measured.avoidable', { kwh: fmt.num(d.avoidable_kwh), cause: topText })}</>}
      </p>
      <ul>
        {shown.map((h) => (
          <li key={h.heat_id}>
            <b>{h.times.tap}</b> {t('supervisor.furnace', { f: h.furnace })} {h.plan_heat_id ?? h.heat_id}:{' '}
            {t('supervisor.measured.heat', { kwh: fmt.num(h.kwh_per_t), plan: fmt.num(h.expected_kwh_per_t), held: h.minutes.holding })}
            {cause(h)}
          </li>
        ))}
      </ul>
      {heats.length > 3 && (
        <button type="button" className="sv-link" onClick={() => setAll(!all)}>
          {all ? t('supervisor.measured.fewer') : t('supervisor.measured.more', { n: heats.length })}
        </button>
      )}
      {(data.meter_min ?? 1) >= 15 && <p className="sv-s">{t('supervisor.measured.coarse')}</p>}
      {data.sample && <p className="sv-s">{t('supervisor.measured.sample')}</p>}
    </section>
  )
}
