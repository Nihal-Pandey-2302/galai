import { useState } from 'react'
import { planLive, type Share } from './api'
import { FALLBACK_MS, LIVE_URL } from './live'
import { setDay } from './store'
import type { DayPlan } from './types'
import { quality, qualityText } from './quality'
import { Button, useI18n } from '../../shell'

/** What the hosted live solver said about this day, from its own answer: the call's time inside the
 *  server, proven or the gap; or that it did not answer and this is the precomputed plan. */
export function LiveNote({ day }: { day: DayPlan }) {
  const { t, fmt } = useI18n()
  if (day.liveFallback) return <p className="sv-s sv-live-fallback" role="status">{t('supervisor.liveSolve.fallback', { s: fmt.num(FALLBACK_MS / 1000) })}</p>
  const l = day.live
  if (!l) return null
  const s = { proven_optimal: l.proven_optimal, mip_gap: l.mip_gap, status: day.plan.solver.status }
  const q = quality(s)
  return (
    <p className="sv-live-note">
      <span className={`pill sv-live-badge ${q.ok ? 'ok' : 'warn'}`} title={t('supervisor.liveSolve.roundTrip', { ms: fmt.num(l.round_trip_ms) })}>
        {t('supervisor.liveSolve.badge', { ms: fmt.num(l.wall_ms), quality: qualityText(s, t, fmt.pct) })}
      </span>{' '}
      <span className="sv-s">{t('supervisor.liveSolve.note')}</span>
    </p>
  )
}

/** The static demo's "Plan it live": the day solved now by the hosted live solver; while a stopped
 *  container starts, "Waking the solver"; with no answer in time, the precomputed plan, labelled. */
export function PlanItLive({ share, day }: { share: Share; day: 'today' | 'tomorrow' }) {
  const { t } = useI18n()
  const [state, setState] = useState<'idle' | 'working' | 'waking'>('idle')
  const [fail, setFail] = useState<string | null>(null)
  if (!share.mock || !LIVE_URL) return null
  const go = async () => {
    setState('working'); setFail(null)
    try {
      setDay(share.token, await planLive(share, day, { onWaking: () => setState('waking') }))
    } catch (e) {
      setFail((e as Error).message)
    } finally {
      setState('idle')
    }
  }
  return (
    <div className="sv-live">
      <Button variant="primary" className="sv-live-go" disabled={state !== 'idle'} onClick={go}>
        {state === 'idle' ? t('supervisor.liveSolve.planIt') : t('supervisor.liveSolve.working')}
      </Button>
      {state === 'waking' && <p className="sv-s" role="status">{t('supervisor.liveSolve.waking')}</p>}
      {fail && <p className="sv-error" role="alert">{t('supervisor.changed.failed', { msg: fail })}</p>}
    </div>
  )
}
