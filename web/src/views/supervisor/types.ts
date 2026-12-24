// The supervisor's data, as the API returns it (s6-api openapi.json: ShareOut,
// PlanOut, ReplanIn, TapIn, TapOut). `Plan` is planning.plan_day's dict as is.

export type Status = 'tapped' | 'running' | 'planned'

export type Move =
  | { ok: true; rs: number; energy_rs: number; demand_rs: number; kwh: number; peak_kva: number }
  | { ok: false; rule: Rule; at: string | null }

export type Rule =
  | 'past' | 'outside_shift' | 'hold' | 'furnace_busy' | 'furnace_down' | 'power_cut'
  | 'supply' | 'contract_demand' | 'cd_headroom' | 'moulds'

export type Heat = {
  id: string
  furnace: string
  grade: string
  tonnes: number
  status: Status
  cold: boolean
  first_slot: number
  start_slot: number
  tap_slot: number
  free_slot: number
  first: string
  start: string
  melt_end: string
  tap: string
  free: string
  hold_min: number
  zone: string
  why?: { earlier?: Move; later?: Move } | null
}

export type Lost = { furnace: string; grade: string; start: string; stopped: string; start_slot: number; stopped_slot: number }

export type Numbers = {
  good_t: number
  energy_rs: number
  demand_rs: number
  total_rs: number
  kwh: number
  kwh_t: number
  rs_t: number                     // per good tonne, energy lines and the day's share of the demand charge
  energy_rs_t?: number             // per good tonne, energy lines only (results.json cost_t basis); row 3b
  demand_rs_t?: number             // per good tonne, the day's share of the demand charge; row 3b
  tco2: number
  tco2_t: number
  peak_kva: number
  billing_demand_kva?: number      // the plan's billed demand for the month (evaluator; the 75% floor applies)
  cold_starts: number
  hold_min: number
  load_kw: number[]                // what the grid meter sees (with PV: the site's load less the solar used)
  load_kva: number[]               // load_kw / the shop's power factor, from the API (max = peak_kva)
  pv?: Pv                          // P7: only when the unit has on-site solar
}

/** On-site solar in a plan (P7, planning._numbers): per 15-min slot from midnight, on the expected (mean) day;
 *  the plan itself is made on a cloudy (p10) day. */
export type Pv = {
  kwp: number
  arrangement: 'btm_zero_export' | 'net_metering'
  pv_kw: number[]
  self_kw: number[]
  export_kw: number[]
  curtailed_kw: number[]
  site_load_kw: number[]
  solar_share_pct: number[]
  pv_kwh: number
  self_kwh: number
  export_kwh: number
  curtailed_kwh: number
  grid_kwh: number
  grid_kwh_t: number
  gsc_rs: number
  surplus_rs: number
  source: string | null
  planned_on: 'p10'
  priced_on: 'mean'
}

export type Plan = {
  kind: 'day'
  date: string | null
  month: number | null
  weekday: string | null
  tariff_id: string
  inputs: Record<string, unknown>
  changes: Change[]
  now: string | null
  now_slot: number | null
  window: [number, number][]
  shifts: [string, string][]
  heats: Heat[]
  lost: Lost[]
  targets: { grade: string; min: number; target: number; planned: number }[]
  shortfall: number
  /** the contract demand and the cap the plan keeps below (planning: CD less its headroom) */
  cd?: { contract_demand_kva: number; headroom_pct: number; cap_kva: number; over_cap_kva: number; reason: string | null } | null
  numbers: Numbers
  solver: { proven_optimal: boolean; mip_gap: number | null; seconds: number | null; time_limit_s: number; status?: string | null }
  vs_usual?: { usual_total_rs: number; saving_rs: number; usual_peak_kva: number; usual_kwh_t?: number }
  /** the usual day's heats (the day vs_usual prices), as served: drawn faint under the plan's heats */
  usual_heats?: Heat[]
  vs_previous?: { previous_total_rs: number; change_rs: number; previous_heats: number; heats: number }
  md_alert?: MdAlert | null
}

export type Band = { zone: string; start_h: number; end_h: number; value: number; adder_rs: number; kind: 'cheap' | 'normal' | 'dear' }
export type Tod = { tariff_id: string; name: string; month: number; tod_kind: 'pct' | 'rs'; energy_charge: number; billing_unit: string; bands: Band[] }

export type Unit = { key: string; name: string; cluster: string; tariff_id: string; synthetic: boolean; furnaces: string[] }

/** One plan as the supervisor sees it: the plan, its unit and its tariff bands. */
export type DayPlan = { id: string; unit: Unit; day: 'today' | 'tomorrow'; tod: Tod; plan: Plan; synthetic: boolean; wall_s?: number
  /** the static demo only: the day is shown at a fixed clock (plan.now), a simulated day, not the device's time */
  demo_clock?: boolean
  /** the static demo only: solved just now by the hosted live solver (row X1); the times are measured, not typed */
  live?: LiveSolve
  /** the static demo only: the live solver did not answer in time, so this is the precomputed plan */
  liveFallback?: boolean }

/** What the hosted live solver says about an answer (galai.live `live` block), plus the round trip this page measured. */
export type LiveSolve = { wall_ms: number; round_trip_ms: number; proven_optimal: boolean; mip_gap: number | null }

export type Change =
  | { kind: 'furnace_down'; furnace: string; from?: string; until?: string }
  | { kind: 'power_cut'; from: string; until: string }
  | { kind: 'mould_line_stop'; from: string; until: string }
  | { kind: 'extra_heats'; n: number; grade?: string }
  | { kind: 'heats'; heats: unknown }
  | { kind: 'actual'; heats: { furnace: string; start: string; grade?: string; hold_min?: number }[] }

export type ChangeKind = 'furnace_down' | 'power_cut' | 'mould_line_stop' | 'extra_heats'

export type Tap = { heat_id: string | null; furnace: string; start: string; planned_start: string | null; late_min: number | null }

// ---------------------------------------------------------------- rig (GET /rig/state, /rig/registers)
export type RawRegister = { register: number; address: number; name: string; type: string; units: string; words: string[]; value: number | string | null }

export type RigState = {
  label: string
  synthetic: boolean
  unit: string
  date: string
  tariff_id: string
  clock: string
  slot: number
  speed: number
  done: boolean
  zone: string
  meter: { kw: number; kva: number; kvar: number; pf: number; v_ll: number; i_avg: number; hz: number; kwh_del_f: number; kvah_del_f: number }
  furnaces: { id: string; down: boolean; busy: boolean }[]
  power_cut: boolean
  faults: { kind: string; furnace?: string | null; minutes: number; clock: string; slot?: number; replanned: boolean; replan_wall_s: number; error: string | null }[]
  md_alert?: MdAlert | null
  md_events?: MdEvent[] | null     // row 5d: what each demand alert led to, oldest first
  scenario?: { label: string; note?: string; overrun?: { time_factor: number } | null } | null   // galai rig --scenario demo (row 5c): a scripted run, labelled on screen
  replans: { clock: string; proven: boolean; gap: number | null; seconds: number | null; heats: number; shortfall: number; cause: string }[]
  gateway: null | {
    label: string
    simulated: boolean
    endpoint: string
    polls: number
    errors: number
    online?: boolean
    last: { clock: string; kw: number; kva: number; pf: number; wh: number; vah: number } | null
    raw: RawRegister[]
    priced?: { metered_kwh: number; actual_rs: number; current_plan_rs: number; original_plan_rs: number; projected_day_rs: number; md_kva: number; error?: string }
  }
}

/** Starting the next planned heat now would lift the month's billed demand.
 * Served by the API (planning, row 3b); the UI never computes the rupees. */
export type MdAlert = {
  heat_id: string
  furnace: string
  planned_start: string
  now?: string
  demand_cap_kva?: number
  threshold_kva?: number          // max(MD so far, the plan's demand cap, the billing floor)
  now_kva: number
  md_so_far_kva: number
  floor_kva: number
  start_now_kva: number
  rs_month: number
  wait_min: number | null
  start_at: string | null
  wait_rs: number | null          // today's cost of waiting wait_min (zone, holding, cold start), from the evaluator
  wait_blocked: Rule | null       // waiting would break this rule; wait_min is then null
  reason?: 'md' | 'cd_headroom' | null   // what starting now would cross: the month's MD, or the contract demand less its headroom
  cd_cap_kva?: number | null      // the contract demand less its headroom (planning.md_alert)
  sample?: boolean
}

export type { ViewProps } from '../../shell'

export type FaultKind = 'furnace_trip' | 'power_cut' | 'mould_line_stop'

/** POST /fault (rig) or /rig/fault (API proxy). proven, gap and the Rs fields are served by the rig
 * when it has them (asked of row 5c); the UI never derives them. */
export type FaultResult = {
  kind: FaultKind
  furnace?: string | null
  minutes: number
  clock: string
  replanned: boolean
  replan_wall_s: number
  error: string | null
  proven?: boolean
  gap?: number | null
  plan_day_rs_before?: number
  plan_day_rs_after?: number
  change_rs?: number
}

/** Row 5d (GET /state md_events): a demand alert and what it led to. Every number is served: the
 *  alert as raised, and the metered outcome priced by the tariff module. */
export type MdEvent = {
  clock: string                     // when the alert was raised
  slot: number
  heat_id: string
  furnace: string
  beside: string[]                  // furnaces drawing when it was due
  response: 'started' | 'waited'
  reason: string | null             // "wait_blocked:<rule>" | "no_wait_fits" | null
  started_at: string | null         // null while the heat has not started (the alert is still live)
  wait_min: number
  alert: { start_now_kva: number; threshold_kva: number; md_so_far_kva: number; floor_kva: number; rs_month: number;
           wait_min?: number | null; start_at?: string | null; wait_rs?: number | null; wait_blocked?: string | null }
  outcome: { md_kva: number | null; rs_month: number | null; avoided_rs_month: number | null; final: boolean }
}

/** P10 (heats.analyse + flag, one per tapped heat), from GET /share/{token}/heats?date=. */
export type HeatRecord = {
  heat_id: string
  plan_heat_id: string | null
  furnace: string
  tonnes: number
  cold: boolean
  times: { switch_on: string; start: string; melt_end: string; tap: string }
  minutes: { holding: number; total: number }
  hold_planned_min: number
  kwh_per_t: number
  expected_kwh_per_t: number
  causes: { cause: string; kwh: number; kwh_per_t: number; confidence: 'high' | 'medium' | 'low' }[]
  likely_cause?: string | null
  flags?: string[]
  quality: string
}
/** heats.day_summary: every figure is a served sum (the UI adds nothing). */
export type HeatsDay = {
  heats: number
  kwh_per_t: number
  expected_kwh_per_t: number
  avoidable_kwh: number
  avoidable_kwh_by_cause: Record<string, number>
  abnormal: number
}
export type Heats = { heats: HeatRecord[]; heats_day: HeatsDay | null; synthetic?: boolean; sample?: boolean
                      date?: string; meter?: 'site' | 'furnace'; meter_min?: number }
