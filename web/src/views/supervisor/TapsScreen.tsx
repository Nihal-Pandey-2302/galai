import { useEffect, useState } from 'react'
import { api } from './api'
import { Frame, Status } from './Frame'
import { baseOf, pathOf } from './paths'
import { nowClock, setToday, useToken, useShare } from './store'
import type { Heat, Tap, ViewProps } from './types'
import { Button, useI18n } from '../../shell'

/** The tap log: one tap when a heat starts melting; how far each heat ran from the plan. */
export function TapsScreen({ params, navigate }: ViewProps) {
  const { t } = useI18n()
  const { token, error: tokenError } = useToken(params)
  const base = baseOf(params)
  const { share, error: shareError } = useShare(token)
  const error = tokenError ?? shareError
  const today = share?.today ?? null
  const [taps, setTaps] = useState<Tap[]>([])
  const [editing, setEditing] = useState<string | null>(null)
  const [time, setTime] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (today && token) api.taps(token, today).then(setTaps)
  }, [token, today])

  if (!today) {
    return <Frame share={share} tab="taps" base={base} navigate={navigate}><Status loading={!share && !error} error={error} /></Frame>
  }
  const heats = [...today.plan.heats].sort((a, b) => a.start_slot - b.start_slot)
  const byId = new Map(taps.map((x) => [x.heat_id, x]))
  // the heat that is due: the first, by switch-on, that has neither started nor been logged
  const due = heats.find((h) => !byId.has(h.id) && h.status !== 'tapped')?.id ?? null
  const log = async (h: Heat, start: string) => {
    if (!token) return
    const tap = await api.tap(token, today, h.id, start)
    setTaps((all) => all.filter((x) => x.heat_id !== h.id).concat(tap))
    setEditing(null)
  }
  // The tap log so far becomes the day's "actual" heats; the rest of the day is re-planned from now.
  const replanFromTaps = async () => {
    if (!token) return
    setBusy(true)
    try {
      const actual = heats.filter((h) => byId.has(h.id)).map((h) => ({ furnace: h.furnace, start: byId.get(h.id)!.start, grade: h.grade, hold_min: h.hold_min }))
      const r = await api.replan(token, today, nowClock(today), [{ kind: 'actual', heats: actual }])
      setToday(token, r)
      navigate(pathOf(base, 'today'))
    } finally {
      setBusy(false)
    }
  }
  const lateText = (x: Tap) => x.late_min == null ? '' : x.late_min === 0 ? t('supervisor.taps.onTime')
    : x.late_min > 0 ? t('supervisor.taps.late', { min: x.late_min }) : t('supervisor.taps.early', { min: -x.late_min })

  return (
    <Frame share={share} tab="taps" base={base} navigate={navigate}>
      <section className="card sv-card">
        <h1>{t('supervisor.taps.title')}</h1>
        <p className="sv-s">{t('supervisor.taps.lead')}</p>
        <p className="sv-s">{t('supervisor.taps.summary', { done: taps.length, n: heats.length })}</p>
        {heats.length === 0 && <p>{t('supervisor.taps.none')}</p>}
        <ol className="sv-taps">
          {heats.map((h) => {
            const x = byId.get(h.id)
            return (
              <li key={h.id} className={`${x ? 'done' : h.status}${h.id === due ? ' due' : ''}`}>
                <div className="sv-tap-main">
                  <span className="sv-l-f">{h.furnace}</span>
                  <div>
                    <b>{t('supervisor.heat', { id: h.id })}</b>
                    <div className="sv-s">{t('supervisor.taps.planned', { time: h.start })}</div>
                    {x && <div><b>{t('supervisor.taps.started', { time: x.start })}</b> · <span className={x.late_min && x.late_min > 0 ? 'dear' : 'cheap'}>{lateText(x)}</span></div>}
                  </div>
                </div>
                {editing === h.id ? (
                  <div className="sv-tap-edit">
                    <input type="time" value={time} onChange={(e) => setTime(e.target.value)} aria-label={t('supervisor.taps.edit')} />
                    <Button variant="primary" disabled={!time} onClick={() => log(h, time)}>{t('supervisor.taps.save')}</Button>
                  </div>
                ) : (
                  <div className="sv-tap-edit">
                    {!x && h.status !== 'tapped' && (h.id === due
                      ? <Button variant="primary" className="sv-tap-big" onClick={() => log(h, nowClock(today))}>{t('supervisor.taps.tapNow')}</Button>
                      : <Button variant="quiet" className="sv-tap-small" onClick={() => log(h, nowClock(today))}>{t('supervisor.taps.tapNow')}</Button>)}
                    <Button variant="quiet" onClick={() => { setEditing(h.id); setTime(x?.start ?? h.start) }}>{t('supervisor.taps.edit')}</Button>
                  </div>
                )}
              </li>
            )
          })}
        </ol>
        {taps.length > 0 && (
          <Button variant="primary" className="sv-go" disabled={busy} onClick={replanFromTaps}>{t('supervisor.taps.replan')}</Button>
        )}
      </section>
    </Frame>
  )
}
