import { useState } from 'react'
import { api, type ReplanResult } from './api'
import { Frame, Status } from './Frame'
import { baseOf, pathOf } from './paths'
import { Lanes } from './Lanes'
import { LiveNote } from './liveSolve'
import { FALLBACK_MS } from './live'
import { SolverPill } from './parts'
import { clockNow, nowSlot, setToday, slotClock, useToken, useShare } from './store'
import type { Change, ChangeKind, ViewProps } from './types'
import { Button, Marker, useI18n } from '../../shell'
import { RUN_LOCALLY } from '../../shell/demo'

const KINDS: ChangeKind[] = ['furnace_down', 'power_cut', 'mould_line_stop', 'extra_heats']

/** "Something changed": one change, re-plan the rest of today from now, show the result and whether it is proven. */
export function ChangedScreen({ params, navigate }: ViewProps) {
  const { t, fmt } = useI18n()
  const { token, error: tokenError } = useToken(params)
  const base = baseOf(params)
  const { share, error: shareError } = useShare(token)
  const error = tokenError ?? shareError
  const today = share?.today ?? null
  const planNow = today ? nowSlot(today) : null
  const [kind, setKind] = useState<ChangeKind | null>(null)
  const [furnace, setFurnace] = useState('')
  const [from, setFrom] = useState('')
  const [until, setUntil] = useState('')
  const [n, setN] = useState(1)
  const [busy, setBusy] = useState(false)
  const [waking, setWaking] = useState(false)      // the hosted live solver is starting a container (static demo)
  const [res, setRes] = useState<ReplanResult | null>(null)
  const [local, setLocal] = useState(false)      // the change runs in the local version only
  const [late, setLate] = useState(false)        // ... because the hosted live solver did not answer in time
  const [fail, setFail] = useState<string | null>(null)
  const now = planNow != null ? slotClock(Math.ceil(planNow)) : clockNow()

  const change = (): Change | null => {
    if (kind === 'furnace_down') return { kind, furnace: furnace || today!.unit.furnaces[0], from: from || undefined, until: until || undefined }
    if (kind === 'power_cut' || kind === 'mould_line_stop') return from && until ? { kind, from, until } : null
    if (kind === 'extra_heats') return { kind, n }
    return null
  }
  const submit = async () => {
    const c = change()
    if (!c || !today || !token) return
    setBusy(true); setWaking(false); setFail(null); setLocal(false)
    try {
      const r = await api.replan(token, today, now, [c], { onWaking: () => setWaking(true) })
      if (r.needsLocal) { setLocal(true); setLate(!!r.liveFallback) }   // not one of the precomputed demo's scripted faults
      else setRes(r)
    } catch (e) {
      setFail((e as Error).message)
    } finally {
      setBusy(false); setWaking(false)
    }
  }
  const accept = () => {
    if (res && token) setToday(token, res)
    navigate(pathOf(base, 'today'))
  }
  const reset = () => { setKind(null); setRes(null); setFail(null); setLocal(false); setFrom(''); setUntil('') }

  return (
    <Frame share={share} tab="changed" base={base} navigate={navigate}>
      <Status loading={!share && !error} error={error} />
      {share && !today && <p className="sv-empty">{t('supervisor.noPlan')}</p>}
      {today && !res && (
        <section className="card sv-card sv-form">
          <h1>{t('supervisor.changed.title')}</h1>
          <p className="sv-s">{t('supervisor.changed.lead')} {t('supervisor.changed.now')}: <b>{now}</b></p>
          <div className="sv-kinds" role="radiogroup" aria-label={t('supervisor.changed.title')}>
            {KINDS.map((k) => (
              <button key={k} type="button" role="radio" aria-checked={kind === k} className={`sv-kind ${k}`} onClick={() => setKind(k)}>
                <span className={`sv-ico ${k}`} aria-hidden="true" />{t(`supervisor.changed.kind.${k}`)}
              </button>
            ))}
          </div>
          {kind === 'furnace_down' && (
            <div className="sv-fields">
              <label>{t('supervisor.changed.which')}
                <div className="seg">
                  {today.unit.furnaces.map((f) => (
                    <button key={f} type="button" aria-pressed={(furnace || today.unit.furnaces[0]) === f} onClick={() => setFurnace(f)}>{f}</button>
                  ))}
                </div>
              </label>
              <label>{t('supervisor.changed.from')}<input type="time" step={900} value={from} placeholder={now} onChange={(e) => setFrom(e.target.value)} /></label>
              <label>{t('supervisor.changed.until')}<input type="time" step={900} value={until} onChange={(e) => setUntil(e.target.value)} />
                <span className="sv-s">{!until && t('supervisor.changed.untilEnd')}</span></label>
            </div>
          )}
          {(kind === 'power_cut' || kind === 'mould_line_stop') && (
            <div className="sv-fields">
              <label>{t('supervisor.changed.from')}<input type="time" step={900} required value={from} onChange={(e) => setFrom(e.target.value)} /></label>
              <label>{t('supervisor.changed.until')}<input type="time" step={900} required value={until} onChange={(e) => setUntil(e.target.value)} /></label>
            </div>
          )}
          {kind === 'extra_heats' && (
            <div className="sv-fields">
              <label>{t('supervisor.changed.howMany')}
                <div className="sv-stepper">
                  <button type="button" onClick={() => setN(Math.max(1, n - 1))} aria-label="-">−</button>
                  <output>{n}</output>
                  <button type="button" onClick={() => setN(Math.min(6, n + 1))} aria-label="+">+</button>
                </div>
              </label>
            </div>
          )}
          {kind && (
            <Button variant="primary" className="sv-go" disabled={busy || !change()} onClick={submit}>
              {busy ? t('supervisor.changed.working') : t('supervisor.changed.submit')}
            </Button>
          )}
          {busy && waking && <p className="sv-s" role="status">{t('supervisor.liveSolve.waking')}</p>}
          {fail && <p className="sv-error" role="alert">{t('supervisor.changed.failed', { msg: fail })}</p>}
          {local && late && <p className="sv-s" role="status">{t('supervisor.liveSolve.fallbackNone', { s: fmt.num(FALLBACK_MS / 1000) })}</p>}
          {local && <p className="sv-s" role="status">{t('supervisor.changed.needsLocal')} <a href={RUN_LOCALLY} target="_blank" rel="noreferrer">{t('common.runLocally')}</a></p>}
        </section>
      )}
      {today && res && (
        <section className="card sv-card sv-result" aria-live="polite">
          <h1>{t('supervisor.changed.done')}</h1>
          {res.live ? <LiveNote day={res} /> : <div className="sv-flags"><SolverPill plan={res.plan} /></div>}
          {res.liveFallback && <LiveNote day={res} />}
          <p className="sv-big-line">
            {(() => {
              const d = res.plan.vs_previous?.change_rs          // the planner's own comparison; never recomputed here
              if (d == null) return t('supervisor.changed.changeNa')
              return Math.abs(d) < 1 ? t('supervisor.changed.sameCost')
                : t('supervisor.changed.change', { v: fmt.rs(Math.abs(d)), dir: t(d > 0 ? 'supervisor.changed.more' : 'supervisor.changed.less') })
            })()} <Marker kind="model" />
          </p>
          <p>{t('supervisor.changed.heatsNow', { n: res.plan.heats.length, old: today.plan.heats.length })}</p>
          {res.plan.shortfall > 0 && <p className="sv-warn">{t('supervisor.changed.short', { n: res.plan.shortfall })}</p>}
          {res.plan.lost.map((l) => (
            <p key={`${l.furnace}${l.start_slot}`} className="sv-warn">{t('supervisor.changed.lostHeat', { f: l.furnace, start: l.start, stopped: l.stopped })}</p>
          ))}
          <Lanes plan={res.plan} tod={res.tod} furnaces={res.unit.furnaces} now={res.plan.now_slot} />
          {res.sample && <p className="sv-s">{t('supervisor.changed.sample')}</p>}
          {res.precomputed && <p className="sv-s">{t('supervisor.changed.precomputed', { now: res.plan.now ?? '' })}</p>}
          <div className="sv-row">
            <Button variant="primary" onClick={accept}>{t('supervisor.changed.open')}</Button>
            <Button variant="quiet" onClick={reset}>{t('supervisor.changed.again')}</Button>
          </div>
        </section>
      )}
    </Frame>
  )
}
