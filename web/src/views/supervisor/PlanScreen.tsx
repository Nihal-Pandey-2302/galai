import { useEffect, useState } from 'react'
import { Frame, Status } from './Frame'
import { baseOf, pathOf } from './paths'
import { hasNormal, Lanes, LanesLegend, span } from './Lanes'
import { DayNumbers, DayTiles, HeatFold, MdAlertCard, NextCard, WhySheet, ZoneTag } from './parts'
import { DayChart } from './DayChart'
import { MeasuredHeats } from './heats'
import { LiveNote, PlanItLive } from './liveSolve'
import { ShareActions } from './share'
import { api } from './api'
import { nowSlot, setDay, useSolarWhatIf, useToken, useShare } from './store'
import type { DayPlan, Heat, ViewProps } from './types'
import { Button, Marker, unitName, useI18n } from '../../shell'


const dayOf = (share: ReturnType<typeof useShare>['share'], day: 'today' | 'tomorrow'): DayPlan | null =>
  share ? (day === 'today' ? share.today : share.tomorrow) : null

/** The day as shown: the solar what-if's plan while that is on and has one for the day, else the unit as it is. */
function useShownDay(share: ReturnType<typeof useShare>['share'], day: 'today' | 'tomorrow') {
  const solar = useSolarWhatIf(share)
  const v = solar.on && solar.variant ? (day === 'today' ? solar.variant.today : solar.variant.tomorrow) : null
  return { solar, d: v ?? dayOf(share, day), whatIf: !!v }
}

/** The switch (demo only) and, while it is on, what the plan shown is. */
function SolarWhatIfBar({ solar, whatIf }: { solar: ReturnType<typeof useSolarWhatIf>; whatIf: boolean }) {
  const { t, fmt } = useI18n()
  if (!solar.offer) return null
  const kwp = fmt.num(solar.offer.kwp)
  return (
    <div className="sv-whatif" id="sv-solar">
      <label className="sv-whatif-switch">
        <input type="checkbox" checked={solar.on} onChange={solar.toggle} />
        {t('supervisor.whatIf.solar', { kwp })}
      </label>
      {whatIf && <p><span className="pill sv-whatif-badge">{t('supervisor.whatIf.badge')}</span> {t('supervisor.whatIf.note', { kwp })}</p>}
      {solar.on && !whatIf && !solar.loading && <p className="sv-s">{solar.error ? t('supervisor.changed.failed', { msg: solar.error }) : t('supervisor.whatIf.none')}</p>}
    </div>
  )
}

/** Today's or tomorrow's plan: the next action, the lanes, the heat list, "why this time". */
export function PlanScreen({ params, navigate, day }: ViewProps & { day: 'today' | 'tomorrow' }) {
  const { t, lang } = useI18n()
  // the plan's date as the screen's language writes a short day ("12 Nov"), Latin digits as elsewhere
  const shortDate = (iso: string) => new Date(`${iso}T00:00`).toLocaleDateString(
    { en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN' }[lang], { day: 'numeric', month: 'short', numberingSystem: 'latn' })
  const { token, error: tokenError } = useToken(params)
  const base = baseOf(params)
  const { share, error: shareError } = useShare(token)
  const error = tokenError ?? shareError
  const [pick, setPick] = useState<Heat | null>(null)
  const [making, setMaking] = useState(false)
  const [makeError, setMakeError] = useState<string | null>(null)
  const { solar, d, whatIf } = useShownDay(share, day)
  // "Plan tomorrow" (spec 9): no plan for the day yet, so ask for one (inside the 3 s live budget)
  const make = async () => {
    if (!token || !share) return
    setMaking(true); setMakeError(null)
    try { setDay(token, await api.makePlan(token, share, day)) } catch (e) { setMakeError((e as Error).message) } finally { setMaking(false) }
  }
  const now = d ? nowSlot(d) : null
  const printPath = `${base}${day === 'today' ? (base.startsWith('/s/') ? '' : '/today') : '/tomorrow'}/print`

  return (
    <Frame share={share} tab={day} base={base} navigate={navigate}>
      <Status loading={!share && !error} error={error} />
      {share && !d && (
        <div className="sv-empty">
          <p>{t('supervisor.noPlan')}</p>
          <Button variant="primary" className="sv-go" disabled={making} onClick={make}>
            {making ? t('supervisor.changed.working') : t(`supervisor.makePlan.${day}`)}
          </Button>
          {makeError && <p className="sv-error" role="alert">{t('supervisor.changed.failed', { msg: makeError })}</p>}
        </div>
      )}
      {d && (
        <>
          <div className="sv-dayline">
            <h1>
              {t(`supervisor.day.${day}`)}{d.plan.date && <span className="sv-date"> · <time dateTime={d.plan.date}>{shortDate(d.plan.date)}</time></span>}
              {d.plan.now && day === 'today' && !d.demo_clock && <span className="sv-date"> · {t('supervisor.changed.now')} {d.plan.now}</span>}
            </h1>
            {d.plan.now && day === 'today' && d.demo_clock && (
              <details className="sv-about">
                <summary title={t('supervisor.demoClock.about')}>{t('supervisor.demoClock.label', { time: d.plan.now })}</summary>
                <p className="sv-s">{t('supervisor.demoClock.note', { time: d.plan.now })}</p>
              </details>
            )}
            <span className="sv-dayline-act"><ShareActions share={share!} day={day} onPrint={() => navigate(printPath)} /></span>
          </div>
          {!whatIf && (day === 'tomorrow' || d.live || d.liveFallback) && (
            <div className="sv-live-row">
              {day === 'tomorrow' && <PlanItLive share={share!} day={day} />}
              <LiveNote day={d} />
            </div>
          )}
          <div className="sv-cols">
            <div className="sv-col">
              {day === 'today' && <div className="sv-o-next"><NextCard plan={d.plan} now={now} /></div>}
              {day === 'today' && !whatIf && d.plan.md_alert && (
                <div className="sv-o-alert"><MdAlertCard alert={d.plan.md_alert} onReplan={() => navigate(pathOf(base, 'changed'))} /></div>
              )}
              <div className="sv-o-solar"><SolarWhatIfBar solar={solar} whatIf={whatIf} /></div>
              <section className="card sv-card sv-o-heats">
                <h2 className="sv-h">{t('supervisor.list.title')}</h2>
                <HeatFold plan={d.plan} tod={d.tod} onPick={setPick} />
                <p className="sv-s">{t('supervisor.list.tapHint')}</p>
              </section>
            </div>
            <div className="sv-col">
              <div className="sv-o-tiles"><DayTiles day={d} /></div>
              <div className="sv-o-day">
                <DayChart plan={d.plan} tod={d.tod} furnaces={d.unit.furnaces} now={day === 'today' ? now : null} onPick={setPick}
                  alert={day === 'today' && !whatIf ? d.plan.md_alert : null} />
              </div>
              {day === 'today' && !whatIf && <div className="sv-o-measured"><MeasuredHeats token={token} day={d} /></div>}
            </div>
          </div>
          <WhySheet heat={pick} tod={d.tod} pv={d.plan.numbers.pv} onClose={() => setPick(null)} />
        </>
      )}
    </Frame>
  )
}

/** A4: the lanes, every heat with a blank "actual" column, signatures. Prints on load with ?print=1. */
export function PrintScreen({ params, query, day }: ViewProps & { day: 'today' | 'tomorrow' }) {
  const { t } = useI18n()
  const { share, error } = useShare(useToken(params).token)
  const { d, whatIf } = useShownDay(share, day)
  useEffect(() => {
    if (d && query.get('print') === '1') setTimeout(() => window.print(), 300)
  }, [d, query])
  if (!d) return <div className="sv"><Status loading={!share && !error} error={error} /></div>
  const heats = [...d.plan.heats].sort((a, b) => a.first_slot - b.first_slot)
  return (
    <div className="sv sv-print">
      <div className="no-print sv-print-bar">
        <Button variant="primary" onClick={() => window.print()}>{t('supervisor.print.button')}</Button>
      </div>
      <header className="sv-print-head">
        <div>
          <h1>{t('supervisor.title')} · {t(`supervisor.day.${day}`)} {d.plan.date ?? ''}</h1>
          <div>{unitName(t, d.unit.key, d.unit.name)}{d.unit.synthetic && <> · <Marker kind="synthetic" /></>}</div>
          {whatIf && <div><b>{t('supervisor.whatIf.badge')}</b>: {t('supervisor.whatIf.note', { kwp: d.plan.numbers.pv?.kwp ?? '' })}</div>}
        </div>
        <div className="sv-print-meta">{t('supervisor.print.sheet')}<br />{d.tod.name}</div>
      </header>
      <Lanes plan={d.plan} tod={d.tod} furnaces={d.unit.furnaces} print />
      <LanesLegend solar={!!d.plan.numbers.pv} normal={hasNormal(d.tod, ...span(d.plan))} usual={!!d.plan.usual_heats?.length} />
      <table className="sv-print-table">
        <thead>
          <tr>
            <th>{t('supervisor.list.colHeat')}</th><th>{t('supervisor.list.colFurnace')}</th>
            <th>{t('supervisor.lanes.legendReheat')}</th><th>{t('supervisor.list.colOn')}</th>
            <th>{t('supervisor.list.colTap')}</th><th>{t('supervisor.list.colZone')}</th>
            <th>{t('supervisor.print.actual')}</th>
          </tr>
        </thead>
        <tbody>
          {heats.map((h) => (
            <tr key={h.id}>
              <td>{h.id}</td><td>{h.furnace}</td><td>{h.cold ? h.first : ''}</td>
              <td className="big">{h.start}</td><td className="big">{h.tap}{h.hold_min > 0 ? ` (+${h.hold_min})` : ''}</td>
              <td><ZoneTag zone={h.zone} tod={d.tod} /></td><td className="blank" />
            </tr>
          ))}
        </tbody>
      </table>
      <DayNumbers day={d} />
      <div className="sv-sign">
        <div>{t('supervisor.print.signSupervisor')}</div>
        <div>{t('supervisor.print.signShift')}</div>
      </div>
      <p className="sv-s">{t('supervisor.print.footer')}</p>
    </div>
  )
}

export const TodayScreen = (p: ViewProps) => <PlanScreen {...p} day="today" />
export const TomorrowScreen = (p: ViewProps) => <PlanScreen {...p} day="tomorrow" />
export const PrintTodayScreen = (p: ViewProps) => <PrintScreen {...p} day="today" />
export const PrintTomorrowScreen = (p: ViewProps) => <PrintScreen {...p} day="tomorrow" />
