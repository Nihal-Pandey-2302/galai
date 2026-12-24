import { useEffect, useRef } from 'react'
import type { DayPlan, Heat, MdAlert, MdEvent, Move, Plan, Pv, Tod } from './types'
import { energyVsUsual } from './energy'
import { Button, gradeName, HowWeKnow, Marker, MeterBar, ProvChip, StatTile, Tiles, useI18n, zoneName } from '../../shell'
import { quality, qualityText } from './quality'

/** The one thing to do next: switch on (or start the lining re-heat), or tap the heat that is melting. */
export function NextCard({ plan, now }: { plan: Plan; now: number | null }) {
  const { t } = useI18n()
  const at = now ?? -Infinity
  const running = plan.heats.find((h) => h.status === 'running' || (h.status !== 'tapped' && h.first_slot <= at && at < h.tap_slot))
  const next = plan.heats.filter((h) => h.status === 'planned' && h.first_slot >= at - 0.01).sort((a, b) => a.first_slot - b.first_slot)[0]
  const mins = next && now != null ? Math.round((next.first_slot - now) * 15) : null
  return (
    <section className="sv-next" aria-live="polite">
      <div className="sv-next-k">{t('supervisor.next.title')}</div>
      {next ? (
        <>
          <div className="sv-next-big">
            <span className="sv-big-time">{next.cold ? next.first : next.start}</span>
            <span>{next.cold ? t('supervisor.next.reheat', { time: next.first }) : t('supervisor.next.switchOn', { f: next.furnace })}</span>
          </div>
          <div className="sv-next-sub">
            {next.cold && <>{t('supervisor.next.switchOn', { f: next.furnace })} {t('supervisor.next.at', { time: next.start })} · </>}
            {t('supervisor.heat', { id: next.id })} · {t('supervisor.tonnes', { t: next.tonnes })} {gradeName(t, next.grade)}
            {mins != null && mins >= 0 && <> · {t('supervisor.next.in', { min: mins })}</>}
          </div>
        </>
      ) : <div className="sv-next-big">{t('supervisor.next.none')}</div>}
      {running && <div className="sv-next-run">{t('supervisor.next.running', { f: running.furnace, time: running.tap })}</div>}
    </section>
  )
}

/** "Wait N min or start now: +Rs X this month": the two choices side by side, a bar (now, billed on, would
 *  reach), and the whole sentence under "How we know". Every number is the API's (planning, row 3b). */
export function MdAlertCard({ alert, onReplan }: { alert: MdAlert | null | undefined; onReplan?: () => void }) {
  const { t, fmt } = useI18n()
  if (!alert) return null
  // over the contract demand's headroom with no rise in the month's billed demand: say what is crossed,
  // not "Rs 0 more this month" (the API's reason and cap; whole-rupee rounding as fmt.rs)
  const cd = alert.reason === 'cd_headroom' && Math.round(alert.rs_month) === 0 && alert.cd_cap_kva != null
  const cap = cd ? fmt.kva(alert.cd_cap_kva!) : ''
  const free = Math.round(alert.wait_rs ?? 0) === 0      // same whole-rupee rounding as fmt.rs
  const sentence = cd
    ? alert.wait_blocked
      ? t('supervisor.md.cd.blocked', { f: alert.furnace, rule: t(`supervisor.why.rule.${alert.wait_blocked}`), cap })
      : alert.wait_min != null
        ? t('supervisor.md.cd.choice', { min: alert.wait_min, at: alert.start_at ?? '', f: alert.furnace, cap })
        : t('supervisor.md.cd.noWait', { f: alert.furnace, cap })
    : alert.wait_blocked
      ? t('supervisor.md.blocked', { f: alert.furnace, rule: t(`supervisor.why.rule.${alert.wait_blocked}`), rs: fmt.rs(alert.rs_month) })
      : alert.wait_min != null
        // waiting that costs nothing today says so, not "Rs 0 more"
        ? free
          ? t('supervisor.md.choiceFree', { min: alert.wait_min, at: alert.start_at ?? '', f: alert.furnace, rs: fmt.rs(alert.rs_month) })
          : t('supervisor.md.choice', { min: alert.wait_min, at: alert.start_at ?? '', f: alert.furnace,
                                       wait: fmt.rs(alert.wait_rs ?? 0), rs: fmt.rs(alert.rs_month) })
        : t('supervisor.md.noWait', { f: alert.furnace, rs: fmt.rs(alert.rs_month) })
  const choices = alert.wait_min != null && !alert.wait_blocked
  const headline = cd ? t('supervisor.md.cd.noWait', { f: alert.furnace, cap }) : t('supervisor.md.headline', { f: alert.furnace })
  const billed = cd ? alert.cd_cap_kva! : (alert.threshold_kva ?? alert.md_so_far_kva)
  return (
    <section className="sv-alert" role="alert">
      <div className="sv-alert-k">{t('supervisor.md.title')}{alert.now && <> · {t('supervisor.md.asOf', { time: alert.now })}</>}</div>
      <div className="sv-alert-big">{choices ? headline : sentence}</div>
      {choices && (
        <div className="sv-choices">
          <div className="sv-choice wait">
            <b>{t('supervisor.md.wait.title', { min: alert.wait_min! })}</b>
            <span>{cd ? t('supervisor.md.wait.cd', { at: alert.start_at ?? '', cap })
              : free ? t('supervisor.md.wait.free', { at: alert.start_at ?? '' })
              : t('supervisor.md.wait.cost', { at: alert.start_at ?? '', wait: fmt.rs(alert.wait_rs ?? 0) })}</span>
          </div>
          <div className="sv-choice now">
            <b>{t('supervisor.md.now.title')}</b>
            <span>{cd ? t('supervisor.md.now.cd', { now: fmt.kva(alert.start_now_kva), cap }) : t('supervisor.md.now.rs', { rs: fmt.rs(alert.rs_month) })}</span>
          </div>
        </div>
      )}
      <MeterBar value={alert.now_kva} max={Math.max(alert.start_now_kva, billed)}
        marks={[
          { at: billed, label: cd ? t('supervisor.md.bar.cap', { kva: fmt.kva(billed) }) : t('supervisor.numbers.billedOn', { kva: fmt.kva(billed) }) },
          { at: alert.start_now_kva, label: t('supervisor.md.bar.reach', { kva: fmt.kva(alert.start_now_kva) }), tone: 'warn' },
        ]}
        valueLabel={t('supervisor.md.bar.now', { kva: fmt.kva(alert.now_kva) })}
        label={t('supervisor.md.bar.aria', { now: fmt.kva(alert.now_kva), md: fmt.kva(billed), start: fmt.kva(alert.start_now_kva) })} />
      <HowWeKnow>
        {choices && <p>{sentence}</p>}
        <p>
          {cd
            ? t('supervisor.md.cd.detail', { now: fmt.kva(alert.start_now_kva), cap })
            : t('supervisor.md.detail', { now: fmt.kva(alert.start_now_kva), md: fmt.kva(alert.threshold_kva ?? alert.md_so_far_kva) })}
          {alert.sample && <> · {t('supervisor.md.sample')}</>}
          {' '}<ProvChip kind="model" />
        </p>
      </HowWeKnow>
      {alert.wait_blocked && onReplan && <Button variant="primary" className="sv-go" onClick={onReplan}>{t('supervisor.md.replan')}</Button>}
    </section>
  )
}

/** Row 5d: what the day's demand alerts led to, newest first, one line each. Only alerts whose heat has
 *  started (the live one is the alert card). Rupees are the rig's: the metered outcome once its quarter
 *  hour has closed ("so far", then "metered" when the heat has tapped), else the alert as raised ("expected"). */
export function MdHistory({ events }: { events: MdEvent[] | null | undefined }) {
  const { t, fmt } = useI18n()
  const done = (events ?? []).filter((e) => e.started_at).slice(-3).reverse()
  if (!done.length) return null
  const basis = (e: MdEvent) => e.outcome.final ? 'metered' : e.outcome.rs_month != null ? 'soFar' : 'expected'
  const line = (e: MdEvent) => {
    const label = t(`supervisor.md.history.${basis(e)}`)
    if (e.response === 'waited') {
      const avoided = e.outcome.avoided_rs_month ?? e.alert.rs_month
      return t('supervisor.md.history.held', { clock: e.clock, heat: e.heat_id, min: e.wait_min, at: e.started_at ?? '', rs: fmt.rs(avoided), basis: label })
    }
    const rs = e.outcome.rs_month ?? e.alert.rs_month
    const why = e.reason?.startsWith('wait_blocked:')
      ? t('supervisor.md.history.because', { rule: t(`supervisor.why.rule.${e.reason.slice('wait_blocked:'.length)}`) })
      : e.reason === 'no_wait_fits' ? t('supervisor.md.history.noFit') : ''
    if (e.outcome.final && Math.round(e.outcome.rs_month ?? 0) === 0)
      return t('supervisor.md.history.startedNoRise', { clock: e.clock, heat: e.heat_id, beside: e.beside.join(', '), why })
    return t('supervisor.md.history.started', { clock: e.clock, heat: e.heat_id, beside: e.beside.join(', '), rs: fmt.rs(rs), basis: label, why })
  }
  return (
    <section className="card sv-card sv-md-history">
      <h2 className="sv-h">{t('supervisor.md.history.title')}</h2>
      <ul>{done.map((e) => <li key={`${e.heat_id}-${e.clock}`}>{line(e)} <Marker kind="model" /></li>)}</ul>
    </section>
  )
}

export function SolverPill({ plan }: { plan: Plan }) {
  const { t, fmt } = useI18n()
  const s = plan.solver
  const label = qualityText(s, t, fmt.pct)
  return (
    <span className={`pill ${quality(s).ok ? 'ok' : 'warn'}`} title={s.seconds == null ? undefined : t('supervisor.solver.seconds', { s: fmt.num(s.seconds, 1) })}>
      {label}
    </span>
  )
}

export function DayNumbers({ day }: { day: DayPlan }) {
  const { t, fmt } = useI18n()
  const p = day.plan
  const n = p.numbers
  return (
    <div className="sv-nums">
      <div>
        <div className="sv-k">{t('supervisor.numbers.cost')} <Marker kind="model" /></div>
        <div className="sv-v">{fmt.rs(n.total_rs)}</div>
        <div className="sv-s">{t('supervisor.numbers.perTonne', { v: fmt.rs(n.rs_t) })}</div>
        {n.energy_rs_t != null && <div className="sv-s">{t('supervisor.numbers.perTonneEnergy', { v: fmt.rs(n.energy_rs_t) })}</div>}
      </div>
      <div>
        <div className="sv-k">{t('supervisor.numbers.peak')}</div>
        <div className="sv-v">{fmt.kva(n.peak_kva)}</div>
        <div className="sv-s">{t('supervisor.heats', { n: p.heats.length })}</div>
      </div>
      <div className="sv-flags">
        <SolverPill plan={p} />
        {p.vs_usual && p.vs_usual.saving_rs > 0 && <span className="pill ok">{t('supervisor.numbers.saving', { v: fmt.rs(p.vs_usual.saving_rs) })}</span>}
        {p.shortfall > 0 && <span className="pill warn">{t('supervisor.numbers.short', { n: p.shortfall })}</span>}
        {p.lost.length > 0 && <span className="pill warn">{t('supervisor.numbers.lost', { n: p.lost.length })}</span>}
      </div>
      {n.pv && <SolarLine pv={n.pv} day={day.day} />}
    </div>
  )
}

/** The day in four figures, led by the plan against the usual day (vs_usual, served), then the day's
 *  electricity, its highest load and the heats with the solver's state. */
export function DayTiles({ day }: { day: DayPlan }) {
  const { t, fmt } = useI18n()
  const p = day.plan
  const n = p.numbers
  const s = p.vs_usual?.saving_rs
  const energy = energyVsUsual(p)
  return (
    <div className="sv-tiles">
      <Tiles>
        {s != null && (
          <StatTile label={t('supervisor.numbers.vsUsual')} tone="galai" chip={<ProvChip kind="model" />}
            // whole-rupee rounding as fmt.rs: a plan that matches the usual day says so, not "Rs 0 less"
            value={Math.round(s) === 0 ? t('supervisor.numbers.same') : s > 0 ? t('supervisor.numbers.less', { v: fmt.rs(s) }) : t('supervisor.numbers.more', { v: fmt.rs(-s) })}
            note={t('supervisor.numbers.sameRules')} />
        )}
        <StatTile label={t('supervisor.numbers.cost')} value={fmt.rs(n.total_rs)} note={t('supervisor.numbers.perTonne', { v: fmt.rs(n.rs_t) })} />
        <StatTile label={t('supervisor.numbers.peak')} value={fmt.kva(n.peak_kva)}
          note={n.billing_demand_kva != null ? t('supervisor.numbers.billedOn', { kva: fmt.kva(n.billing_demand_kva) }) : undefined} />
        <StatTile label={t('supervisor.list.title')} value={fmt.num(p.heats.length)} note={<SolverPill plan={p} />} />
      </Tiles>
      {(p.shortfall > 0 || p.lost.length > 0) && (
        <div className="sv-flags">
          {p.shortfall > 0 && <span className="pill warn">{t('supervisor.numbers.short', { n: p.shortfall })}</span>}
          {p.lost.length > 0 && <span className="pill warn">{t('supervisor.numbers.lost', { n: p.lost.length })}</span>}
        </div>
      )}
      {energy && (
        // shown, not folded: the plan's kWh per tonne against the usual day's (energyVsUsual)
        <p className="sv-s sv-energy">{t(energy === 'same' ? 'supervisor.numbers.energySame' : 'supervisor.numbers.energyLower')} <ProvChip kind="model" /></p>
      )}
      {n.energy_rs_t != null && (
        <HowWeKnow><p>{t('supervisor.numbers.perTonneEnergy', { v: fmt.rs(n.energy_rs_t) })} <ProvChip kind="model" /></p></HowWeKnow>
      )}
      {n.pv && <SolarLine pv={n.pv} day={day.day} />}
    </div>
  )
}

function HeatRow({ h, tod, onPick }: { h: Heat; tod: Tod; onPick?: (h: Heat) => void }) {
  const { t } = useI18n()
  return (
    <li className={h.status}>
      <button type="button" onClick={onPick && (() => onPick(h))} disabled={!onPick}>
        <span className="sv-l-time">{h.cold ? h.first : h.start}</span>
        <span className="sv-l-f">{h.furnace}</span>
        <span className="sv-l-main">
          <b>{t('supervisor.heat', { id: h.id })}</b>
          <span className="sv-l-sub">
            {t('supervisor.list.colTap')} {h.tap}
            {h.cold && <> · {t('supervisor.list.cold')}</>}
            {h.hold_min > 0 && <> · {t('supervisor.list.wait', { min: h.hold_min })}</>}
            {' · '}<ZoneTag zone={h.zone} tod={tod} />
          </span>
        </span>
        <span className={`sv-l-st ${h.status}`}>{t(`supervisor.status.${h.status}`)}</span>
      </button>
    </li>
  )
}

/** The heat list with the past folded: tapped heats in one line, the next three open, the rest in one line. */
export function HeatFold({ plan, tod, onPick, open = 3 }: { plan: Plan; tod: Tod; onPick?: (h: Heat) => void; open?: number }) {
  const { t } = useI18n()
  const heats = [...plan.heats].sort((a, b) => a.first_slot - b.first_slot || a.furnace.localeCompare(b.furnace))
  const done = heats.filter((h) => h.status === 'tapped')
  const ahead = heats.filter((h) => h.status !== 'tapped')
  const shown = ahead.slice(0, open)
  const rest = ahead.slice(open)
  const fold = (summary: string, list: Heat[]) => (
    <li className="sv-fold">
      <details>
        <summary>{summary}</summary>
        <ol className="sv-list">{list.map((h) => <HeatRow key={h.id} h={h} tod={tod} onPick={onPick} />)}</ol>
      </details>
    </li>
  )
  return (
    <ol className="sv-list">
      {done.length > 0 && fold(t('supervisor.list.tappedFold', { n: done.length, first: done[0].id, last: done[done.length - 1].id }), done)}
      {shown.map((h) => <HeatRow key={h.id} h={h} tod={tod} onPick={onPick} />)}
      {rest.length > 0 && fold(t('supervisor.list.moreFold', { n: rest.length, time: rest.reduce((m, h) => (h.tap_slot > m.tap_slot ? h : m)).tap }), rest)}
      {plan.lost.map((l) => (
        <li key={`lost-${l.furnace}-${l.start_slot}`} className="lost">
          <button type="button" disabled>
            <span className="sv-l-time">{l.start}</span>
            <span className="sv-l-f">{l.furnace}</span>
            <span className="sv-l-main"><span className="sv-l-sub">{l.start} → {l.stopped}</span></span>
            <span className="sv-l-st lost">{t('supervisor.status.lost')}</span>
          </button>
        </li>
      ))}
    </ol>
  )
}

/** The day's own solar (P7), as served: used on site, and what was curtailed or exported (today's tense or tomorrow's). */
function SolarLine({ pv, day }: { pv: Pv; day: 'today' | 'tomorrow' }) {
  const { t, fmt } = useI18n()
  const zero = pv.arrangement === 'btm_zero_export'
  return (
    <div className="sv-solar">
      <div className="sv-k">{t('supervisor.numbers.solarTitle', { kwp: fmt.num(pv.kwp) })} <Marker kind="model" /></div>
      <div className="sv-s">
        {t(`supervisor.numbers.solar.${day}`, { used: fmt.kwh(pv.self_kwh), made: fmt.kwh(pv.pv_kwh) })}
        {zero && pv.curtailed_kwh >= 1 && <> {t(`supervisor.numbers.solarCurtailed.${day}`, { kwh: fmt.kwh(pv.curtailed_kwh) })}</>}
        {!zero && pv.export_kwh >= 1 && <> {t(`supervisor.numbers.solarExported.${day}`, { kwh: fmt.kwh(pv.export_kwh) })}</>}
      </div>
      <div className="sv-s">{t('supervisor.numbers.solarCloudy')}</div>
    </div>
  )
}

/** A heat's ToD zone as the supervisor reads it: cheap, normal or dear, with the tariff's own zone name. */
export function ZoneTag({ zone, tod }: { zone: string; tod: Tod }) {
  const { t } = useI18n()
  const kind = tod.bands.find((b) => b.zone === zone)?.kind ?? 'normal'
  // the band says cheap / normal / dear; the zone's own name follows only where it adds to it (A to D, night, solar hours)
  const band = t(`supervisor.lanes.${kind}`)
  const name = zoneName(t, zone)
  return <span className={`sv-zt ${kind}`} title={zone}>{band}{name !== band ? ` (${name})` : ''}</span>
}

export function HeatList({ plan, tod, onPick }: { plan: Plan; tod: Tod; onPick?: (h: Heat) => void }) {
  const { t } = useI18n()
  const heats = [...plan.heats].sort((a, b) => a.first_slot - b.first_slot || a.furnace.localeCompare(b.furnace))
  return (
    <ol className="sv-list">
      {heats.map((h) => (
        <li key={h.id} className={h.status}>
          <button type="button" onClick={onPick && (() => onPick(h))} disabled={!onPick}>
            <span className="sv-l-time">{h.cold ? h.first : h.start}</span>
            <span className="sv-l-f">{h.furnace}</span>
            <span className="sv-l-main">
              <b>{t('supervisor.heat', { id: h.id })}</b>
              <span className="sv-l-sub">
                {t('supervisor.list.colTap')} {h.tap}
                {h.cold && <> · {t('supervisor.list.cold')}</>}
                {h.hold_min > 0 && <> · {t('supervisor.list.wait', { min: h.hold_min })}</>}
                {' · '}<ZoneTag zone={h.zone} tod={tod} />
              </span>
            </span>
            <span className={`sv-l-st ${h.status}`}>{t(`supervisor.status.${h.status}`)}</span>
          </button>
        </li>
      ))}
      {plan.lost.map((l) => (
        <li key={`lost-${l.furnace}-${l.start_slot}`} className="lost">
          <button type="button" disabled>
            <span className="sv-l-time">{l.start}</span>
            <span className="sv-l-f">{l.furnace}</span>
            <span className="sv-l-main"><span className="sv-l-sub">{l.start} → {l.stopped}</span></span>
            <span className="sv-l-st lost">{t('supervisor.status.lost')}</span>
          </button>
        </li>
      ))}
    </ol>
  )
}

function MoveRow({ name, move }: { name: 'earlier' | 'later'; move: Move | undefined }) {
  const { t, fmt } = useI18n()
  if (!move) return null
  let body
  if (!move.ok) {
    body = <><b>{t('supervisor.why.blocked')}</b>: {t(`supervisor.why.rule.${move.rule}`)}{move.at && <> ({t('supervisor.why.at', { time: move.at })})</>}</>
  } else if (Math.abs(move.rs) < 0.5) {
    body = <b>{t('supervisor.why.same')}</b>
  } else {
    body = (
      <>
        <b className={move.rs > 0 ? 'dear' : 'cheap'}>
          {move.rs > 0 ? t('supervisor.why.costs', { v: fmt.rs(move.rs) }) : t('supervisor.why.saves', { v: fmt.rs(-move.rs) })}
        </b>
        {Math.abs(move.demand_rs) >= 0.5 && <span className="sv-s"> · {t('supervisor.why.demand', { v: fmt.rs(move.demand_rs) })}</span>}
      </>
    )
  }
  return (
    <div className="sv-move">
      <div className="sv-move-k">{t(`supervisor.why.${name}`)}</div>
      <div>{body}</div>
    </div>
  )
}

/** "Why this time": what moving this heat 15 min would do (planning.why_this_time, inside each heat). */
export function WhySheet({ heat, tod, pv, onClose }: { heat: Heat | null; tod: Tod; pv?: Pv; onClose: () => void }) {
  const { t, fmt } = useI18n()
  // own solar at switch-on (P7): the served share of the plant's load, on the expected day
  const slot = heat ? ((heat.start_slot % 96) + 96) % 96 : 0
  const sun = heat && pv && pv.pv_kw[slot] > 0 ? pv.solar_share_pct[slot] : null
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (heat && !d.open) d.showModal()
    if (!heat && d.open) d.close()
  }, [heat])
  return (
    <dialog ref={ref} className="sv-sheet" onClose={onClose} onClick={(e) => { if (e.target === ref.current) onClose() }}>
      {heat && (
        <div>
          <h2>{t('supervisor.why.title', { time: heat.start })}</h2>
          <p className="sv-s">
            {t('supervisor.heat', { id: heat.id })} · {t('supervisor.furnace', { f: heat.furnace })} · {gradeName(t, heat.grade)} · {t('supervisor.tonnes', { t: heat.tonnes })}
          </p>
          <div className="sv-times">
            {heat.cold && <div><span>{t('supervisor.lanes.legendReheat')}</span><b>{heat.first}</b></div>}
            <div><span>{t('supervisor.list.colOn')}</span><b>{heat.start}</b></div>
            <div><span>{t('supervisor.list.colTap')}</span><b>{heat.tap}</b></div>
            <div><span>{t('supervisor.list.colZone')}</span><b><ZoneTag zone={heat.zone} tod={tod} /></b></div>
          </div>
          {sun != null && <p className="sv-s">{t('supervisor.why.solar', { time: heat.start, pct: fmt.pct(sun, 0) })} <Marker kind="model" /></p>}
          {heat.status !== 'planned' || !heat.why ? <p>{t('supervisor.why.started')}</p> : (
            <>
              <MoveRow name="earlier" move={heat.why.earlier} />
              <MoveRow name="later" move={heat.why.later} />
              <p className="sv-s">{t('supervisor.why.note')} <Marker kind="model" /></p>
            </>
          )}
          <Button variant="primary" onClick={onClose} autoFocus>{t('supervisor.why.close')}</Button>
        </div>
      )}
    </dialog>
  )
}
