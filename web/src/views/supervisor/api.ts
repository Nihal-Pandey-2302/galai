// Supervisor data. Two sources behind one interface:
//  - live: the row 6 API (share-token endpoints, s6-api openapi.json) when
//    VITE_API_URL is set;
//  - mock (the static demo): the precomputed demo files in web/public/demo (row 10a's
//    `galai demo-data`: plans, re-plans for the scripted faults, the scripted meter day),
//    falling back to the fixtures in web/src/fixtures/supervisor (make.py there).
// When the row 7 shell's useApi() lands, its client replaces this file's fetches.
import type { Change, DayPlan, Heats, FaultKind, FaultResult, MdAlert, Plan, RawRegister, RigState, Tap, Tod, Unit } from './types'
import { LIVE_URL, LiveUnavailable, solveLive, type LiveOptions } from './live'
import { demoIndex, demoRig, demoUnit, demoWhatIf, frameIndex, rigRegisters as demoRegisters, rigState as demoState, type DemoRig, type DemoUnit } from '../../shell/demo'

const API = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '')

export type Share = { token: string; unit: Unit; today: DayPlan | null; tomorrow: DayPlan | null; mock: boolean
                      /** demo only: a labelled what-if the screens may offer (P16), loaded on demand */
                      solarWhatIf?: { kwp: number; arrangement: string } | null }
/** The unit's plans if the recommended rooftop solar were installed (demo only, a labelled what-if). */
export type SolarWhatIf = { kwp: number; arrangement: string; today: DayPlan | null; tomorrow: DayPlan | null; sample?: boolean }
/** sample: a fixture; precomputed: from the static demo's files; needsLocal: this change is not in
 *  the precomputed demo and runs in the local version (and the hosted live solver did not answer) */
export type ReplanResult = DayPlan & { sample?: boolean; precomputed?: boolean; needsLocal?: boolean }

export interface SupervisorApi {
  share(token: string): Promise<Share>
  makePlan(token: string, share: Share, day: 'today' | 'tomorrow'): Promise<DayPlan>
  /** opts: the static demo's hosted live solver only (onWaking while a container starts) */
  replan(token: string, plan: DayPlan, now: string, changes: Change[], opts?: LiveOptions): Promise<ReplanResult>
  tap(token: string, plan: DayPlan, heatId: string, start: string): Promise<Tap>
  taps(token: string, plan: DayPlan): Promise<Tap[]>
  rigState(): Promise<{ state: RigState; live: boolean; precomputed?: boolean }>
  /** the static demo only: the scripted rig day's frames, for the Meter's own playback; null when a rig is read */
  rigDay(): Promise<DemoRig | null>
  /** P10 heat analytics for a plan's day; null where there are none (the static demo, a unit without a meter) */
  heats(token: string, plan: DayPlan): Promise<Heats | null>
  rigRegisters(): Promise<RawRegister[]>
  /** demo only: the share's solar what-if plans (Share.solarWhatIf says whether there is one) */
  solarWhatIf(share: Share): Promise<SolarWhatIf | null>
  rigFault(kind: FaultKind, furnace: string | null, minutes: number): Promise<FaultResult>
}

// ---------------------------------------------------------------- mock (fixtures)
type Fixture = { unit: Unit; day: 'today' | 'tomorrow'; tod: Tod; plan: Plan; change?: Change }
const files = import.meta.glob<{ default: Fixture }>('../../fixtures/supervisor/*.*.json')
const fixture = async (name: string): Promise<Fixture | null> => {
  const f = files[`../../fixtures/supervisor/${name}.json`]
  return f ? (await f()).default : null
}
const asDay = (f: Fixture, id: string): DayPlan => ({ id, unit: f.unit, day: f.day, tod: f.tod, plan: f.plan, synthetic: f.unit.synthetic })

/** In mock mode a share token is "demo-<fleet unit key>". */
export const mockToken = (unit: string) => `demo-${unit}`
const unitOf = (token: string) => token.replace(/^demo-/, '')

const tapKey = (token: string, plan: DayPlan) => `galai.sv.taps.${token}.${plan.plan.date ?? plan.day}`
const readTaps = (k: string): Tap[] => {
  try { return JSON.parse(localStorage.getItem(k) ?? '[]') as Tap[] } catch { return [] }
}
const minutes = (hhmm: string) => { const [h, m] = hhmm.split(':').map(Number); return h * 60 + m }

/** Mock only: ?md=wait or ?md=blocked shows a demand-alert sample from planning.md_alert (fixture, labelled sample). */
async function mdSample(key: string): Promise<MdAlert | null> {
  const which = new URLSearchParams(location.hash.split('?')[1] ?? '').get('md')
  if (which !== 'wait' && which !== 'blocked') return null
  const f = files[`../../fixtures/supervisor/${key}.md_alert.json`]
  return f ? ((await f()).default as unknown as Record<string, MdAlert | null>)[which] : null
}

/** Mock only: ?mdev=alert|waited|started shows a rig state captured from galai rig --scenario demo (row 5d). */
const mdStates = import.meta.glob<{ default: RigState }>('../../fixtures/supervisor/rig-state-md-*.json')
async function mdEventSample(): Promise<RigState | null> {
  const which = new URLSearchParams(location.hash.split('?')[1] ?? '').get('mdev')
  const load = which ? mdStates[`../../fixtures/supervisor/rig-state-md-${which}.json`] : undefined
  return load ? (await load()).default : null
}

/** Mock only: ?pv=sample offers Kolhapur medium with rooftop PV (P7, make.py --pv-only) as the solar
 *  what-if, before (or instead of) the static demo's own variant file. */
const pvSample = () => new URLSearchParams(location.hash.split('?')[1] ?? '').get('pv') === 'sample'

/** The static demo's files for a unit, or null where there are none (then the fixtures). */
const demo = (key: string): Promise<DemoUnit | null> => demoUnit(key).catch(() => null)
const fromDemo = (d: DemoUnit, key: string, which: 'today' | 'tomorrow', md: MdAlert | null): DayPlan => {
  const o = d[which] as PlanOut
  const unit = toUnit({ ...(d.unit as UnitSummary), key }, o.plan)
  const day = toDay(o, unit, which)
  if (which !== 'today') return day
  // the scripted day's demand alert belongs to today's plan (the live system raises it in the request),
  // and only while the demo clock is before it
  const alert = (md ?? d.md_alerts[0] ?? null) as MdAlert | null
  const pinned = pinDemoClock(day, demoCue(d, alert))
  const at = alert ? daySlot(pinned.plan, alert.planned_start) : null
  return alert && (at == null || pinned.plan.now_slot == null || pinned.plan.now_slot < at)
    ? { ...pinned, plan: { ...pinned.plan, md_alert: alert } } : pinned
}

/** "HH:MM" as a slot of the plan's day (past midnight = 96 + slot when the window runs past it). */
const daySlot = (p: Plan, hhmm: string | null | undefined): number | null => {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm ?? '')
  if (!m) return null
  let s = Number(m[1]) * 4 + Number(m[2]) / 15
  const [a, b] = [p.window[0][0], p.window[p.window.length - 1][1]]
  if (s < a && s + 96 <= b) s += 96
  return s
}

/** Where the static demo's clock stands: 15 min before the unit's scripted demand alert (the cue), else
 *  15 min before its first scripted fault, so what the tour shows is still ahead. */
const DEMO_LEAD_SLOTS = 1
const demoCue = (d: DemoUnit, alert: MdAlert | null): string | null =>
  alert?.planned_start ?? (d.replans[0]?.now ?? null)

/** The precomputed day as of the demo clock, the way the fixtures read as of their "now": heats done
 *  by then are tapped, the one under way is running. No figure changes; the plan is the same. */
const pinDemoClock = (day: DayPlan, cue: string | null): DayPlan => {
  const at = daySlot(day.plan, cue)
  if (at == null) return day
  const now = Math.max(day.plan.window[0][0], at - DEMO_LEAD_SLOTS)
  const heats = day.plan.heats.map((h) => (h.status !== 'planned' ? h
    : h.tap_slot <= now ? { ...h, status: 'tapped' as const }
    : h.first_slot <= now ? { ...h, status: 'running' as const } : h))
  const mins = Math.round(now * 15) % 1440                  // a cue off the quarter hour (11:05) gives 10:50
  const hm = `${String(Math.floor(mins / 60)).padStart(2, '0')}:${String(mins % 60).padStart(2, '0')}`
  return { ...day, demo_clock: true, plan: { ...day.plan, now: hm, now_slot: now, heats } }
}
/** The supervisor's change kinds and the demo's scripted faults */
const DEMO_FAULT: Partial<Record<Change['kind'], string>> = { furnace_down: 'furnace_trip', power_cut: 'power_cut', mould_line_stop: 'mould_line_stop' }

const mock: SupervisorApi = {
  async share(token) {
    const key = unitOf(token)
    const md = await mdSample(key)
    const pv = pvSample() ? await fixture(`${key}.pv`) : null
    const sampleOffer = pv?.plan.numbers.pv ? { kwp: pv.plan.numbers.pv.kwp, arrangement: pv.plan.numbers.pv.arrangement } : null
    const d = await demo(key)
    if (d) {
      const today = fromDemo(d, key, 'today', md)
      const ref = d.what_ifs?.find((w) => w.kind === 'solar')
      return { token, unit: today.unit, today, tomorrow: fromDemo(d, key, 'tomorrow', null), mock: true,
               solarWhatIf: sampleOffer ?? (ref ? { kwp: ref.kwp, arrangement: ref.arrangement } : null) }
    }
    const loaded = await fixture(`${key}.today`)
    const today = loaded && md ? { ...loaded, plan: { ...loaded.plan, md_alert: md } } : loaded
    const tomorrow = await fixture(`${key}.tomorrow`)
    if (!today && !tomorrow) throw new Error(`unknown unit ${key}`)
    const unit = (today ?? tomorrow)!.unit
    return { token, unit, today: today && asDay(today, `${key}-today`), tomorrow: tomorrow && asDay(tomorrow, `${key}-tomorrow`), mock: true,
             solarWhatIf: sampleOffer }
  },
  async solarWhatIf(share) {
    if (!share.solarWhatIf) return null
    const key = unitOf(share.token)
    if (pvSample()) {               // the fixture (make.py --pv-only): today only
      const f = await fixture(`${key}.pv`)
      return f && { ...share.solarWhatIf, today: asDay(f, `${key}-pv`), tomorrow: null, sample: true }
    }
    const d = await demo(key)
    const ref = d?.what_ifs?.find((w) => w.kind === 'solar')
    if (!d || !ref) return null
    const v = await demoWhatIf(ref.file)
    const unit = share.unit
    return { kwp: ref.kwp, arrangement: ref.arrangement,
             today: v.today && pinDemoClock({ ...toDay(v.today as PlanOut, unit, 'today'), id: `${key}-solar-today` },
                                            demoCue(d, (d.md_alerts[0] ?? null) as MdAlert | null)),
             tomorrow: v.tomorrow && { ...toDay(v.tomorrow as PlanOut, unit, 'tomorrow'), id: `${key}-solar-tomorrow` } }
  },
  async makePlan(token, share, day) {
    const d = day === 'today' ? share.today : share.tomorrow
    if (d) return d
    throw new Error(`no ${day} fixture for ${token}`)
  },
  async replan(token, plan, now, changes, opts) {
    const kind = [...changes].reverse().find((c) => c.kind !== 'actual')?.kind ?? 'actual'
    const d = await demo(unitOf(token))
    let fallback = false
    if (d && LIVE_URL) {
      // the hosted live solver re-plans from the moment the change starts (as the scripted faults do), from
      // the demo's today plan; if it does not answer in time, the precomputed re-plan below, labelled
      const slot = (t: string) => daySlot(plan.plan, t) ?? -1
      const at = changes.map((c) => ('from' in c && c.from ? c.from : now)).reduce((a, b) => (slot(b) > slot(a) ? b : a), now)
      try {
        const { out, live } = await solveLive<PlanOut>('/replan', { unit: unitOf(token), now: at, changes }, opts)
        return { ...toDay(out, plan.unit, plan.day), id: `${plan.id}-live-${Date.now()}`, live }
      } catch (e) {
        if (!(e instanceof LiveUnavailable)) throw e
        fallback = true
      }
    }
    if (!fallback) await new Promise((r) => setTimeout(r, 400))
    if (d) {
      // the demo holds one precomputed re-plan per scripted fault; anything else runs in the local version
      const r = d.replans.find((x) => x.fault === DEMO_FAULT[kind as Change['kind']] && x.plan)
      if (!r) return { ...plan, needsLocal: true, liveFallback: fallback }
      return { ...toDay(r.plan as PlanOut, plan.unit, plan.day), precomputed: true, liveFallback: fallback }
    }
    // The fixtures hold one re-plan per kind of change, made at 11:20 (make.py).
    const f = kind === 'actual' ? null : await fixture(`${unitOf(token)}.changed.${kind}`)
    if (!f) return { ...plan, sample: true }
    return { ...asDay(f, `${plan.id}-${kind}`), sample: true }
  },
  async tap(token, plan, heatId, start) {
    const h = plan.plan.heats.find((x) => x.id === heatId)
    const tap: Tap = { heat_id: heatId, furnace: h?.furnace ?? '', start, planned_start: h?.start ?? null,
                       late_min: h ? minutes(start) - minutes(h.start) : null }
    const k = tapKey(token, plan)
    const all = readTaps(k).filter((x) => x.heat_id !== heatId).concat(tap)
    try { localStorage.setItem(k, JSON.stringify(all)) } catch { /* private window: taps live for this page only */ }
    return tap
  },
  async taps(token, plan) { return readTaps(tapKey(token, plan)) },
  async heats() {
    // mock only, behind ?heats=sample: one simulated day from P10 (its heat ids and times are its own, so the
    // hosted demo does not show it next to a different plan)
    if (new URLSearchParams(location.hash.split('?')[1] ?? '').get('heats') !== 'sample') return null
    const f = await import('../../fixtures/supervisor/heats-day.json')
    return { ...(f.default as unknown as Heats), sample: true }
  },
  async rigDay() {
    if (rigChosen() || await mdEventSample()) return null
    return demoRig(await rigUnit()).catch(() => null)
  },
  async rigState() {
    if (rigChosen()) {               // only a rig the user pointed at: the hosted demo does not probe localhost
      try {
        const r = await fetch(`${rigUrl()}/state`, { signal: AbortSignal.timeout(1500) })
        if (r.ok) return { state: (await r.json()) as RigState, live: true }
      } catch { /* no rig running: the precomputed day, or the recorded sample */ }
    }
    const mdev = await mdEventSample()
    if (mdev) return { state: mdev, live: false }
    const key = await rigUnit()
    const rig = await demoRig(key).catch(() => null)
    if (rig) return { state: demoState(rig, frameIndex(rig)) as unknown as RigState, live: false, precomputed: true }
    const s = await import('../../fixtures/supervisor/rig-state.json')
    const state = s.default as unknown as RigState
    return { state: { ...state, md_alert: await mdSample(state.unit) }, live: false }
  },
  async rigFault(kind, furnace, minutes) {
    const r = await fetch(`${rigUrl()}/fault`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                body: JSON.stringify({ kind, furnace, minutes }) })
    const body = await r.json()
    if (!r.ok || body.error && !('replanned' in body)) throw new Error(body.error ?? `${r.status}`)
    return body as FaultResult
  },
  async rigRegisters() {
    if (rigChosen()) {
      try {
        const r = await fetch(`${rigUrl()}/registers`, { signal: AbortSignal.timeout(1500) })
        if (r.ok) return ((await r.json()) as { registers: RawRegister[] }).registers
      } catch { /* fall through */ }
    }
    const rig = await demoRig(await rigUnit()).catch(() => null)
    if (rig) return demoRegisters(rig, frameIndex(rig)) as unknown as RawRegister[]
    const s = await import('../../fixtures/supervisor/rig-registers.json')
    return (s.default as unknown as { registers: RawRegister[] }).registers
  },
}

/** The unit whose recorded meter day plays back: the one in the address (/u/<id or key>/live,
 *  /s/demo-<key>/live). Demo ids 1-5 follow the demo index's order, as the shell's mock numbers them. */
async function rigUnit(): Promise<string> {
  const m = location.hash.match(/#\/(?:u|s)\/([^/?]+)/)
  const k = m ? decodeURIComponent(m[1]).replace(/^demo-/, '') : ''
  if (!/^\d+$/.test(k)) return k || 'kolhapur_medium'
  const idx = await demoIndex().catch(() => null)
  return Object.keys(idx?.units ?? {})[Number(k) - 1] ?? 'kolhapur_medium'     // units is keyed by fleet key, in the mock's order
}

/** In demo mode a local rig is read only once the user names one (?rig=... or the address box),
 *  so the hosted demo never knocks on localhost; until then the recorded day plays back. */
export function rigChosen(): boolean {
  if (new URLSearchParams(location.hash.split('?')[1] ?? '').get('rig')) return true
  try { return localStorage.getItem('galai.sv.rig') !== null } catch { return false }
}

/** The rig's HTTP address: ?rig=http://host:port, else the last one used, else galai rig's default. */
export function rigUrl(): string {
  const q = new URLSearchParams(location.hash.split('?')[1] ?? '').get('rig')
  if (q) { try { localStorage.setItem('galai.sv.rig', q) } catch { /* ignore */ } return q.replace(/\/$/, '') }
  try { return localStorage.getItem('galai.sv.rig') ?? 'http://127.0.0.1:8765' } catch { return 'http://127.0.0.1:8765' }
}

// ---------------------------------------------------------------- live (row 6 API)
type PlanOut = { id: number; date: string | null; synthetic: boolean; wall_s: number; tod?: Tod; md_alert?: MdAlert | null; plan: Plan & { tod?: Tod } }
type UnitSummary = { key?: string; fleet_key?: string | null; name: string; cluster?: string; tariff_id: string; synthetic: boolean }

const call = async <T,>(path: string, body?: unknown): Promise<T> => {
  const r = await fetch(`${API}${path}`, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`)
  return (await r.json()) as T
}

// Furnace ids from the plan's own profile (UnitSummary.furnaces is a description, "2 x 1 t, 700 kW each").
const furnacesOf = (plan: Plan | undefined): string[] => {
  const prof = (plan as (Plan & { profile?: { furnaces?: { id: string }[] } }) | undefined)?.profile
  return prof?.furnaces?.map((f) => f.id) ?? [...new Set(plan?.heats.map((h) => h.furnace) ?? [])].sort()
}
const toUnit = (u: UnitSummary, plan: Plan | undefined): Unit => ({
  key: u.key ?? u.fleet_key ?? '', name: u.name, cluster: u.cluster ?? '', tariff_id: u.tariff_id, synthetic: u.synthetic,
  furnaces: furnacesOf(plan),
})
const isoDate = (offset: number) => {
  const d = new Date(Date.now() + offset * 864e5)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const toDay = (o: PlanOut, unit: Unit, day: 'today' | 'tomorrow'): DayPlan =>
  ({ id: String(o.id), unit, day, tod: (o.tod ?? o.plan.tod)!, synthetic: o.synthetic, wall_s: o.wall_s,
     plan: o.md_alert !== undefined ? { ...o.plan, md_alert: o.md_alert } : o.plan })

const live: SupervisorApi = {
  async share(token) {
    const s = await call<{ unit: UnitSummary; today: PlanOut | null; tomorrow: PlanOut | null }>(`/share/${token}`)
    const unit = toUnit(s.unit, (s.today ?? s.tomorrow)?.plan)
    return { token, unit, today: s.today && toDay(s.today, unit, 'today'), tomorrow: s.tomorrow && toDay(s.tomorrow, unit, 'tomorrow'), mock: false }
  },
  async makePlan(token, share, day) {
    const o = await call<PlanOut>(`/share/${token}/plans`, { date: isoDate(day === 'today' ? 0 : 1) })
    const unit = share.unit.furnaces.length ? share.unit : { ...share.unit, furnaces: furnacesOf(o.plan) }
    return toDay(o, unit, day)
  },
  async replan(token, plan, now, changes) {
    const o = await call<PlanOut>(`/share/${token}/plans/${plan.id}/replan`, { now, changes })
    return toDay(o, plan.unit, plan.day)
  },
  async tap(token, plan, heatId, start) {
    return call<Tap>(`/share/${token}/plans/${plan.id}/taps`, { heat_id: heatId, start })
  },
  async taps() { return [] },        // row 6 has no GET for taps yet; the view keeps the ones it logged
  async rigState() { return { state: await call<RigState>('/rig/state'), live: true } },
  async rigDay() { return null },
  async heats(token, plan) {
    try {
      return await call<Heats>(`/share/${token}/heats${plan.plan.date ? `?date=${plan.plan.date}` : ''}`)
    } catch { return null }      // no meter data for the day (or an API without P10): the card stays away
  },
  async rigRegisters() { return (await call<{ registers: RawRegister[] }>('/rig/registers')).registers },
  async rigFault(kind, furnace, minutes) { return call<FaultResult>('/rig/fault', { kind, furnace, minutes }) },
  async solarWhatIf() { return null },   // the live system plans the unit as it is
}

export const api: SupervisorApi = API ? live : mock

/** The static demo only: the unit's plan for the demo's today or tomorrow from the hosted live solver,
 *  or the precomputed plan, labelled, when it does not answer in time (live.ts). */
export async function planLive(share: Share, day: 'today' | 'tomorrow', opts?: LiveOptions): Promise<DayPlan> {
  const key = unitOf(share.token)
  try {
    const { out, live } = await solveLive<PlanOut>('/plan', { unit: key, day }, opts)
    return { ...toDay(out, share.unit, day), id: `${share.token}-live-${day}-${Date.now()}`, live }
  } catch (e) {
    if (!(e instanceof LiveUnavailable)) throw e
    // the demo's own file, not the share: the share may hold an earlier live answer by now
    const d = await demo(key)
    if (!d) throw e
    return { ...fromDemo(d, key, day, null), liveFallback: true }
  }
}
export const isMock = !API
