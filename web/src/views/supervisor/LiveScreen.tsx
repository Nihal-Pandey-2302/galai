import { useEffect, useState } from 'react'
import { api, isMock, rigUrl } from './api'
import { Frame } from './Frame'
import { baseOf, pathOf } from './paths'
import { FaultCard } from './faults'
import { MdAlertCard, MdHistory } from './parts'
import { useToken, useShare } from './store'
import type { RigState, ViewProps } from './types'
import { Button, Marker, StatTile, Tiles, useI18n, zoneName } from '../../shell'
import { EVENT_S, PLAYBACK_S, rigState as demoState, type DemoRig } from '../../shell/demo'
import { MeterDay } from './DayChart'
import { RUN_LOCALLY } from '../../shell/demo'
import { parseHash } from '../../shell/router'

const POLL_MS = 2000

/** A frame worth lingering on in playback: an alert, or a fault or re-plan that appears in it (as the shell's loop). */
function eventful(rig: DemoRig, i: number): boolean {
  const s = rig.frames[i].state as unknown as RigState, p = i > 0 ? rig.frames[i - 1].state as unknown as RigState : null
  return !!s.md_alert || (s.faults?.length ?? 0) > (p?.faults?.length ?? 0) || (s.replans?.length ?? 0) > (p?.replans?.length ?? 0)
}

/** The software-in-the-loop meter (spec 7.5, 9): big live readings, plan vs metered rupees, raw registers.
 * A simulated EM6400NG, never shown as a physical one: no logo, no faceplate. In the static demo the scripted
 * day plays back here, with play, pause and "go to the alert" / "go to the trip". */
export function LiveScreen({ params, navigate }: ViewProps) {
  const { t, fmt } = useI18n()
  const base = baseOf(params)
  const { share } = useShare(useToken(params).token)
  const [polled, setPolled] = useState<{ state: RigState; live: boolean; precomputed?: boolean } | null>(null)
  const [raw, setRaw] = useState(false)
  const [url, setUrl] = useState(rigUrl)
  const [poke, setPoke] = useState(0)            // a fault was injected: read the state again now
  const [rig, setRig] = useState<DemoRig | null | undefined>(undefined)   // undefined: not known yet
  const [pi, setPi] = useState<number | null>(null)
  const [playing, setPlaying] = useState(true)
  const [seen, setSeen] = useState<Record<number, number>>({})           // a read rig: kVA by slot, as polled

  useEffect(() => { let gone = false; api.rigDay().then((r) => { if (!gone) setRig(r) }); return () => { gone = true } }, [url])
  const alertAt = rig ? rig.frames.findIndex((f) => (f.state as unknown as RigState).md_alert) : -1
  const tripAt = rig ? rig.frames.findIndex((f) => ((f.state as unknown as RigState).faults?.length ?? 0) > 0) : -1
  // the day opens two frames before its demand alert and plays; '?at=alert' (the tour's alert step) opens on the
  // alert itself, paused, as "Go to the alert" does
  useEffect(() => {
    if (!rig || pi != null) return
    if (alertAt >= 0 && parseHash().query.get('at') === 'alert') { setPi(alertAt); setPlaying(false) } else setPi(alertAt > 1 ? alertAt - 2 : 0)
  }, [rig]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!rig || pi == null || !playing) return
    const id = setTimeout(() => setPi((pi + 1) % rig.frames.length), (eventful(rig, pi) ? EVENT_S : PLAYBACK_S) * 1000)
    return () => clearTimeout(id)
  }, [rig, pi, playing])

  useEffect(() => {
    if (rig !== null) return                      // the static demo plays its own frames
    let gone = false
    let timer: ReturnType<typeof setTimeout>
    const tick = async () => {
      try {
        const s = await api.rigState()
        if (!gone) {
          setPolled(s)
          setSeen((h) => (h[s.state.slot] === s.state.meter.kva ? h : { ...h, [s.state.slot]: s.state.meter.kva }))
        }
      } catch { /* keep the last reading */ }
      if (!gone) timer = setTimeout(tick, POLL_MS)
    }
    tick()
    return () => { gone = true; clearTimeout(timer) }
  }, [url, poke, rig])

  const st = rig && pi != null ? { state: demoState(rig, pi) as unknown as RigState, live: false, precomputed: true } : polled
  const s = st?.state
  const g = s?.gateway
  const m = s?.meter
  // the simulated meter's label in the screen's language; a real meter's (product and protocol names) as sent
  const sent = g?.label ?? s?.label
  const label = !sent || /^simulated meter/i.test(sent) ? t(/\bRTU\b/.test(sent ?? '') ? 'supervisor.live.labelRtu' : 'supervisor.live.label') : sent
  const factor = s?.scenario?.overrun?.time_factor
  const scenarioNote = factor ? t('supervisor.live.scenarioNote', { pct: fmt.num(Math.round((factor - 1) * 100)) }) : s?.scenario?.note

  // the day so far: kVA by slot from the frames played (static) or the readings polled (a rig)
  const bySlot: Record<number, number> = rig && pi != null
    ? Object.fromEntries(rig.frames.slice(0, pi + 1).map((f) => { const x = f.state as unknown as RigState; return [x.slot, x.meter.kva] }))
    : seen
  const alertFrame = rig && alertAt >= 0 && pi != null && alertAt <= pi ? rig.frames[alertAt].state as unknown as RigState : null
  const marks = [
    ...(alertFrame ? [{ slot: alertFrame.slot, label: t('supervisor.live.markAlert', { time: alertFrame.clock }), tone: 'alert' as const }]
      : (s?.md_events ?? []).slice(0, 1).map((e) => ({ slot: e.slot, label: t('supervisor.live.markAlert', { time: e.clock }), tone: 'alert' as const }))),
    ...(s?.faults ?? []).filter((f) => f.slot != null && f.kind === 'furnace_trip').slice(0, 1)
      .map((f) => ({ slot: f.slot!, label: t('supervisor.live.markTrip', { time: f.clock }), tone: 'trip' as const })),
  ]
  const plan = share?.today?.plan ?? null

  return (
    <Frame share={share} tab="live" base={base} navigate={navigate}>
      <div className="sv-dayline"><h1>{t('supervisor.nav.live')}</h1></div>
      <section className="card sv-card sv-meter" aria-live="polite">
        <div className="sv-meter-label">{label}</div>
        {st && (
          <div className="sv-flags">
            <span className={`pill ${st.live ? 'ok' : 'warn'}`}>{st.live ? t('supervisor.live.online') : st.precomputed ? t('supervisor.live.precomputed') : t('supervisor.live.sample')}</span>
            {s?.synthetic && <Marker kind="synthetic" />}
            {s?.scenario && <span className="pill warn" title={scenarioNote}>{t('supervisor.live.scenario')}</span>}
            {s && <span className="sv-s">{t('supervisor.live.clock', { time: s.clock })}{!st.precomputed && <> · {t('supervisor.live.speed', { x: fmt.num(s.speed) })}</>}</span>}
          </div>
        )}
        {st && !st.live && !st.precomputed && <p className="sv-s">{t('supervisor.live.offline')}</p>}
        {m && (
          <Tiles>
            <StatTile label={t('supervisor.live.kw')} value={fmt.num(m.kw)} />
            <StatTile label={t('supervisor.live.kva')} value={fmt.num(m.kva)} />
            <StatTile label={t('supervisor.live.pf')} value={fmt.num(m.pf, 2)} />
            <StatTile label={t('supervisor.live.kvah')} value={fmt.num(m.kvah_del_f)} note={<span title={s!.zone}>{t('supervisor.live.zone')}: {zoneName(t, s!.zone)}</span>} />
          </Tiles>
        )}
        {s && (
          <div className="sv-furnaces">
            {s.furnaces.map((f) => (
              <span key={f.id} className={`sv-fchip ${f.down ? 'down' : f.busy ? 'busy' : 'idle'}`}>
                {f.id} · {t(`supervisor.live.${f.down ? 'furnaceDown' : f.busy ? 'furnaceBusy' : 'furnaceIdle'}`)}
              </span>
            ))}
            {s.power_cut && <span className="sv-fchip down">{t('supervisor.live.powerCut')}</span>}
          </div>
        )}
      </section>

      <MdAlertCard alert={s?.md_alert} onReplan={() => navigate(pathOf(base, 'changed'))} />
      {plan && s && (
        <MeterDay plan={plan} bySlot={bySlot} marks={marks} now={s.slot}>
          {rig && pi != null && (
            <div className="sv-row sv-play">
              <Button variant="quiet" onClick={() => setPlaying(!playing)} aria-pressed={!playing}>{playing ? t('supervisor.live.pause') : t('supervisor.live.play')}</Button>
              {alertAt >= 0 && <Button variant="quiet" onClick={() => { setPi(alertAt); setPlaying(false) }}>{t('supervisor.live.toAlert')}</Button>}
              {tripAt >= 0 && <Button variant="quiet" onClick={() => { setPi(tripAt); setPlaying(false) }}>{t('supervisor.live.toTrip')}</Button>}
            </div>
          )}
        </MeterDay>
      )}
      <MdHistory events={s?.md_events} />

      {/* demo only: a running simulated rig, never the recorded sample, never a real meter */}
      {st?.live && s?.synthetic && g?.simulated !== false && <FaultCard state={s} onDone={() => setPoke((n) => n + 1)} />}
      {st?.precomputed && (
        <section className="card sv-card">
          <p className="sv-s">{t('supervisor.live.faultsLocal')} <a href={RUN_LOCALLY} target="_blank" rel="noreferrer">{t('common.runLocally')}</a></p>
        </section>
      )}

      {g?.priced && !g.priced.error && (
        <section className="card sv-card">
          <p>{t('supervisor.live.priced', { actual: fmt.rs(g.priced.actual_rs), plan: fmt.rs(g.priced.current_plan_rs) })} <Marker kind="model" /></p>
          <p className="sv-s">{t('supervisor.live.projected', { v: fmt.rs(g.priced.projected_day_rs) })} · {t('supervisor.live.md', { v: fmt.kva(g.priced.md_kva) })}</p>
        </section>
      )}

      {s && (s.faults.length > 0 || s.replans.length > 0) && (
        <section className="card sv-card">
          <h2 className="sv-h">{t('supervisor.live.replans')}</h2>
          <ul className="sv-events">
            {s.replans.map((r, i) => (
              <li key={i}>
                {r.seconds == null   // precomputed: wall-clock times are not recorded
                  ? t('supervisor.live.replannedPre', { clock: r.clock, cause: t(`supervisor.changed.kind.${r.cause === 'furnace_trip' ? 'furnace_down' : r.cause}`) })
                  : t('supervisor.live.replanned', { clock: r.clock, cause: t(`supervisor.changed.kind.${r.cause === 'furnace_trip' ? 'furnace_down' : r.cause}`), s: fmt.num(r.seconds, 2) })}
                {' '}<span className={`pill ${r.proven ? 'ok' : 'warn'}`}>{r.proven ? t('supervisor.solver.proven') : r.gap == null ? t('supervisor.solver.gapUnknown') : t('supervisor.solver.gap', { gap: fmt.pct(r.gap * 100, 1) })}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {g && (
        <section className="card sv-card">
          <div className="sv-row">
            <Button variant="quiet" onClick={() => setRaw(!raw)} aria-expanded={raw}>{raw ? t('supervisor.live.hideRaw') : t('supervisor.live.raw')}</Button>
            <span className="sv-s">{t('supervisor.live.polls', { n: g.polls, e: g.errors })} · {g.endpoint}</span>
          </div>
          {raw && (
            <div className="tbl-wrap">
              <table className="sv-raw">
                <thead><tr>
                  <th className="r">{t('supervisor.live.colAddress')}</th><th>{t('supervisor.live.colName')}</th>
                  <th>{t('supervisor.live.colWords')}</th><th className="r">{t('supervisor.live.colValue')}</th>
                </tr></thead>
                <tbody>
                  {g.raw.map((r) => (
                    <tr key={r.address}>
                      <td className="r num">{r.address}</td><td>{r.name} <span className="sv-s">{r.type}</span></td>
                      <td className="num">{r.words.join(' ')}</td>
                      <td className="r num">{typeof r.value === 'number' ? fmt.num(r.value, Number.isInteger(r.value) ? 0 : 2) : r.value} {r.units}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {isMock && !st?.precomputed && (   // the static demo plays its recorded day: no rig to point at
        <section className="card sv-card no-print">
          <label className="sv-s">{t('supervisor.live.url')}{' '}
            <input type="url" defaultValue={url} onBlur={(e) => {
              const v = e.target.value.trim().replace(/\/$/, '')
              try { localStorage.setItem('galai.sv.rig', v) } catch { /* ignore */ }
              setUrl(v)
            }} />
          </label>
        </section>
      )}
    </Frame>
  )
}
