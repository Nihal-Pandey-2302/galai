import { useEffect, useState } from 'react'
import { api, isMock, rigUrl } from './api'
import { Frame } from './Frame'
import { baseOf, pathOf } from './paths'
import { FaultCard } from './faults'
import { MdAlertCard, MdHistory } from './parts'
import { useToken, useShare } from './store'
import type { RigState, ViewProps } from './types'
import { Button, Marker, useI18n, zoneName } from '../../shell'
import { RUN_LOCALLY } from '../../shell/demo'

const POLL_MS = 2000

/** The software-in-the-loop meter (spec 7.5, 9): big live readings, plan vs metered rupees, raw registers.
 * A simulated EM6400NG, never shown as a physical one: no logo, no faceplate. */
export function LiveScreen({ params, navigate }: ViewProps) {
  const { t, fmt } = useI18n()
  const base = baseOf(params)
  const { share } = useShare(useToken(params).token)
  const [st, setSt] = useState<{ state: RigState; live: boolean; precomputed?: boolean } | null>(null)
  const [raw, setRaw] = useState(false)
  const [url, setUrl] = useState(rigUrl)
  const [poke, setPoke] = useState(0)            // a fault was injected: read the state again now

  useEffect(() => {
    let gone = false
    let timer: ReturnType<typeof setTimeout>
    const tick = async () => {
      try {
        const s = await api.rigState()
        if (!gone) setSt(s)
      } catch { /* keep the last reading */ }
      if (!gone) timer = setTimeout(tick, POLL_MS)
    }
    tick()
    return () => { gone = true; clearTimeout(timer) }
  }, [url, poke])

  const s = st?.state
  const g = s?.gateway
  const m = s?.meter
  // the simulated meter's label in the screen's language; a real meter's (product and protocol names) as sent
  const sent = g?.label ?? s?.label
  const label = !sent || /^simulated meter/i.test(sent) ? t(/\bRTU\b/.test(sent ?? '') ? 'supervisor.live.labelRtu' : 'supervisor.live.label') : sent
  const factor = s?.scenario?.overrun?.time_factor
  const scenarioNote = factor ? t('supervisor.live.scenarioNote', { pct: fmt.num(Math.round((factor - 1) * 100)) }) : s?.scenario?.note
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
          <div className="sv-readings">
            <div><span>{t('supervisor.live.kw')}</span><b>{fmt.num(m.kw)}</b></div>
            <div><span>{t('supervisor.live.kva')}</span><b>{fmt.num(m.kva)}</b></div>
            <div><span>{t('supervisor.live.pf')}</span><b>{fmt.num(m.pf, 2)}</b></div>
            <div><span>{t('supervisor.live.kvah')}</span><b>{fmt.num(m.kvah_del_f)}</b></div>
            <div><span>{t('supervisor.live.zone')}</span><b title={s!.zone}>{zoneName(t, s!.zone)}</b></div>
          </div>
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
