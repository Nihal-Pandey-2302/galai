// Supervisor data. Two sources behind one interface:
//  - live: the row 6 API (share-token endpoints, s6-api openapi.json) when
//    VITE_API_URL is set;
//  - mock: fixtures from planning.plan_day / replan (web/src/fixtures/supervisor,
//    see make.py there), so the views work before the API does.
// When the row 7 shell's useApi() lands, its client replaces this file's fetches.
import type { Change, DayPlan, FaultKind, FaultResult, MdAlert, Plan, RawRegister, RigState, Tap, Tod, Unit } from './types'

const API = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '')

export type Share = { token: string; unit: Unit; today: DayPlan | null; tomorrow: DayPlan | null; mock: boolean }
export type ReplanResult = DayPlan & { sample?: boolean }

export interface SupervisorApi {
  share(token: string): Promise<Share>
  makePlan(token: string, share: Share, day: 'today' | 'tomorrow'): Promise<DayPlan>
  replan(token: string, plan: DayPlan, now: string, changes: Change[]): Promise<ReplanResult>
  tap(token: string, plan: DayPlan, heatId: string, start: string): Promise<Tap>
  taps(token: string, plan: DayPlan): Promise<Tap[]>
  rigState(): Promise<{ state: RigState; live: boolean }>
  rigRegisters(): Promise<RawRegister[]>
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

const mock: SupervisorApi = {
  async share(token) {
    const key = unitOf(token)
    const md = await mdSample(key)
    const loaded = await fixture(`${key}.today`)
    const today = loaded && md ? { ...loaded, plan: { ...loaded.plan, md_alert: md } } : loaded
    const tomorrow = await fixture(`${key}.tomorrow`)
    if (!today && !tomorrow) throw new Error(`unknown unit ${key}`)
    const unit = (today ?? tomorrow)!.unit
    return { token, unit, today: today && asDay(today, `${key}-today`), tomorrow: tomorrow && asDay(tomorrow, `${key}-tomorrow`), mock: true }
  },
  async makePlan(token, share, day) {
    const d = day === 'today' ? share.today : share.tomorrow
    if (d) return d
    throw new Error(`no ${day} fixture for ${token}`)
  },
  async replan(token, plan, _now, changes) {
    // The fixtures hold one re-plan per kind of change, made at 11:20 (make.py).
    const kind = [...changes].reverse().find((c) => c.kind !== 'actual')?.kind ?? 'actual'
    const f = kind === 'actual' ? null : await fixture(`${unitOf(token)}.changed.${kind}`)
    await new Promise((r) => setTimeout(r, 400))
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
  async rigState() {
    try {
      const r = await fetch(`${rigUrl()}/state`, { signal: AbortSignal.timeout(1500) })
      if (r.ok) return { state: (await r.json()) as RigState, live: true }
    } catch { /* no rig running: fall back to the recorded sample */ }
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
    try {
      const r = await fetch(`${rigUrl()}/registers`, { signal: AbortSignal.timeout(1500) })
      if (r.ok) return ((await r.json()) as { registers: RawRegister[] }).registers
    } catch { /* fall through */ }
    const s = await import('../../fixtures/supervisor/rig-registers.json')
    return (s.default as unknown as { registers: RawRegister[] }).registers
  },
}

/** The rig's HTTP address: ?rig=http://host:port, else the last one used, else galai rig's default. */
export function rigUrl(): string {
  const q = new URLSearchParams(location.hash.split('?')[1] ?? '').get('rig')
  if (q) { try { localStorage.setItem('galai.sv.rig', q) } catch { /* ignore */ } return q.replace(/\/$/, '') }
  try { return localStorage.getItem('galai.sv.rig') ?? 'http://127.0.0.1:8765' } catch { return 'http://127.0.0.1:8765' }
}

// ---------------------------------------------------------------- live (row 6 API)
type PlanOut = { id: number; date: string | null; synthetic: boolean; wall_s: number; tod?: Tod; md_alert?: MdAlert | null; plan: Plan & { tod?: Tod } }
type UnitSummary = { key?: string; name: string; cluster?: string; tariff_id: string; synthetic: boolean }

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
  key: u.key ?? '', name: u.name, cluster: u.cluster ?? '', tariff_id: u.tariff_id, synthetic: u.synthetic,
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
  async rigRegisters() { return (await call<{ registers: RawRegister[] }>('/rig/registers')).registers },
  async rigFault(kind, furnace, minutes) { return call<FaultResult>('/rig/fault', { kind, furnace, minutes }) },
}

export const api: SupervisorApi = API ? live : mock
export const isMock = !API
