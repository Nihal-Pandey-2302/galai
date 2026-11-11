import { useState } from 'react'
import { Button, useI18n } from '../../shell'
import { api } from './api'
import type { FaultKind, FaultResult, RigState } from './types'

const FAULTS: { kind: FaultKind; minutes: number }[] = [
  { kind: 'furnace_trip', minutes: 30 },
  { kind: 'power_cut', minutes: 20 },
  { kind: 'mould_line_stop', minutes: 30 },
]

/** Demo controls for the software-in-the-loop rig: inject a fault, see the live re-plan.
 * Shown only while a running simulated rig answers (never on a recorded sample or a real meter). */
export function FaultCard({ state, onDone }: { state: RigState; onDone: () => void }) {
  const { t, fmt } = useI18n()
  const [furnace, setFurnace] = useState(state.furnaces[0]?.id ?? 'A')
  const [busy, setBusy] = useState<FaultKind | null>(null)
  const [res, setRes] = useState<FaultResult | null>(null)
  const [fail, setFail] = useState<string | null>(null)

  const fire = async (kind: FaultKind, minutes: number) => {
    setBusy(kind); setFail(null); setRes(null)
    try {
      setRes(await api.rigFault(kind, kind === 'power_cut' ? null : furnace, minutes))
      onDone()
    } catch (e) {
      setFail((e as Error).message)
    } finally {
      setBusy(null)
    }
  }
  // proven and gap: the rig's answer if it carries them, else its log entry for this re-plan
  const logged = res && state.replans.find((r) => r.clock >= res.clock && r.cause === res.kind)
  const proven = res?.proven ?? logged?.proven
  const gap = res?.gap ?? logged?.gap ?? null

  return (
    <section className="card sv-card sv-faults">
      <h2 className="sv-h">{t('supervisor.live.fault.title')} <span className="sv-marker">{t('supervisor.live.fault.label')}</span></h2>
      <p className="sv-s">{t('supervisor.live.fault.lead')}</p>
      <div className="sv-row">
        <span className="sv-s">{t('supervisor.changed.which')}</span>
        <div className="seg" role="group" aria-label={t('supervisor.changed.which')}>
          {state.furnaces.map((f) => (
            <button key={f.id} type="button" aria-pressed={furnace === f.id} onClick={() => setFurnace(f.id)}>{f.id}</button>
          ))}
        </div>
      </div>
      <div className="sv-fault-btns">
        {FAULTS.map(({ kind, minutes }) => (
          <Button key={kind} variant="danger" disabled={busy !== null || state.done} onClick={() => fire(kind, minutes)}>
            {busy === kind ? t('supervisor.changed.working') : t(`supervisor.live.fault.${kind}`, { f: furnace, min: minutes })}
          </Button>
        ))}
      </div>
      {fail && <p className="sv-error" role="alert">{t('supervisor.changed.failed', { msg: fail })}</p>}
      {res && (
        <div className="sv-fault-res" aria-live="polite">
          <b>{res.clock} · {t(`supervisor.live.fault.${res.kind}`, { f: res.furnace ?? '', min: res.minutes })}</b>
          <div>
            {res.replanned ? t('supervisor.live.fault.replanned', { s: fmt.num(res.replan_wall_s, 2) }) : t('supervisor.live.fault.notReplanned')}
            {res.replanned && proven !== undefined && (
              <> · <span className={`pill ${proven ? 'ok' : 'warn'}`}>
                {proven ? t('supervisor.solver.proven') : gap == null ? t('supervisor.solver.gapUnknown') : t('supervisor.solver.gap', { gap: fmt.pct(gap * 100, 1) })}
              </span></>
            )}
          </div>
          {res.replanned && (
            <div className="sv-s">
              {res.change_rs != null
                ? t('supervisor.live.fault.change', { v: fmt.rs(Math.abs(res.change_rs)), dir: t(res.change_rs >= 0 ? 'supervisor.changed.more' : 'supervisor.changed.less') })
                : t('supervisor.changed.changeNa')}
            </div>
          )}
          {res.error && <p className="sv-error">{res.error}</p>}
        </div>
      )}
    </section>
  )
}
