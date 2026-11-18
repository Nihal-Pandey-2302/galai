// Shared by the owner, auditor and cluster views (row 9). Every number comes from
// the API (or the mock reading data/views.json, fleet.json, results.json); this file
// only types and selects, it never derives a figure.

export type Dist = { mean: number; p5: number; p25: number; p50: number; p75: number; p95: number; min: number; max: number; n: number }
export type Range2 = [number, number]

export type Savings = {
  month: string
  tariff_id: string
  tonnage: number
  actual_rs: number
  baseline_rs: number
  saving_rs: number
  saving_pct: number
  saving_range_rs: Range2
  rs_t: { actual: number; baseline: number }
  kwh_t: { actual: number; baseline: number }
  tco2_t: { actual: number; baseline: number }
  billing_demand_kva: { actual: number; baseline: number }
  zones: Record<string, { actual_pct: number; baseline_pct: number; shift_pp: number; hours: string }>
  normalised: string[]
  not_normalised: string[]
  confidence: string
  action: { code: 'peak' | 'move_heats' | 'contract_demand' | 'keep'; params: Record<string, number | string>; text: string }
}
/** fleet.json units[k].benefit (row 3c): a level and coded reasons, each with its numbers. */
export type BenefitReason =
  | { code: 'savings'; params: { energy_pct: number; bill_pct: number; reading: 'guard' | 'no_guard'; other_bill_pct: number; other_reading: 'guard' | 'no_guard' }; text: string }
  | { code: 'md_rise'; params: { usual_kva: number; galai_kva: number }; text: string }
  | { code: 'heats_lost'; params: { extra_per_day: number }; text: string }
  | { code: 'one_crucible'; params: Record<string, never>; text: string }
  | { code: 'high_melt_use'; params: { melt_use_pct: number }; text: string }
export type Benefit = { level: 'low' | 'moderate' | 'good'; reasons: BenefitReason[]; bill_saving_pct: number; energy_saving_pct: number }

export type OwnerCard = {
  unit: string
  tariff_id: string
  month: string
  marker: 'synthetic' | 'measured'
  benefit?: Benefit | null
  savings: Savings
  benchmark: { kwh_per_good_t: { low: number; high: number; source: string } }
  calibration: { confidence: string; reasons: string[]; months: number }
}
export type Flag = { code: string; applies: boolean; evidence: Record<string, number | string | string[] | null>; rule: string; source: string }
export type Ecm = {
  name: string
  capex_lakh: number
  capex_lakh_range: Range2
  saving_lakh_yr: number
  saving_lakh_yr_range: Range2
  payback_yr: number | null
  payback_yr_range: Range2 | null
  kwh_t_cut_pct: number
  kwh_t_cut_pct_range: Range2
  effect: { model: number; range: Range2; of: string }
  proven_optimal: boolean
  sources: { capex: string; effect: string }
}
export type Audit = {
  /** GET /units/{id}/audit: quick | computing (the full audit runs in the background) | done; views.json has none */
  status?: 'quick' | 'computing' | 'done'
  unit: string
  tariff_id: string
  synthetic: boolean
  benchmark: {
    kwh_per_good_t: { unit: number; low: number; high: number; source: string }
    rs_per_good_t: { unit: number; source: string }
    melt_kwh_per_t_liquid: { unit: number | null; unit_range: [number | null, number | null]; low: number; high: number; source: string }
    furnace_kwh_per_kg: { thyristor: number; igbt: number; source: string }
    months: number
  }
  utilisation: { melt_utilisation_pct: number; definition: string }
  flags: Flag[]
  scheduler: { saving_lakh_yr: number; capex_lakh: number; proven_optimal: boolean; basis: string }
  ecm: Ecm[]
  /** what the retrofit rows are applied to: nominal energy, the measured one, or nominal with no calibration */
  ecm_basis?: { code: 'nominal' | 'measured' | 'nominal_uncalibrated'; measured_above_nominal_pct: number | null; text: string }
  package: { capex_lakh: number; saving_lakh_yr: number; payback_yr: number | null; kwh_t_cut_pct: number; adeetie_energy_pct: number; passes_adeetie_energy_test: boolean; proven_optimal: boolean }
  /** the contract demand that would have cost least on the unit's own bills (contract.recommend, P11); absent on older data */
  contract_demand?: ContractDemand
  /** an APFC panel on the unit's own bills (apfc.row, P12); null when the bills carry no kWh and kVAh, absent on older data */
  apfc?: Apfc | null
  sources: Record<string, string>
}

type Pair = { current: number; recommended: number }
export type ContractDemand = {
  tariff_id: string
  months: number
  first_month: string
  last_month: string
  current_kva: number
  recommended_kva: number
  direction: 'keep' | 'lower' | 'raise'
  headroom_pct: number
  step_kva: number
  max_md_kva: number
  max_md_month: string
  year_rs: Pair
  saving_rs_year: number
  lines_rs_year: Record<'demand_rs' | 'excess_rs' | 'lf_incentive_rs' | 'duty_rs', Pair>
  current: {
    months_over: number
    months_at_floor: number
    excess_rs_year: number
    months_over_with_margin: number
    revision_triggered_with_margin: boolean
    revision: {
      year: 'financial' | 'calendar'
      /** which year the rule reads: GERC reads the last financial year */
      period?: 'financial' | 'last_financial' | 'calendar'
      /** an overrun counts only at this % or more over contract demand (GERC: 5); 0 elsewhere */
      min_over_pct?: number
      /** GERC: the revised value is the mean of `n` overrun MDs, the `pick` ones when there are more (ASSUMPTION) */
      mean_of?: { n: number; pick: 'highest' | 'lowest'; assumption: boolean; text: string } | null
      trigger_overruns: number
      worst_year: string | null
      worst_overruns: number
      triggered: boolean
      one_more_triggers: boolean
      /** what the revised value is: the year's highest MD (MSEDCL), the lowest of the overrun months (UPPCL), their mean (GERC) */
      revised_to?: 'highest' | 'lowest' | 'mean_of_overruns'
      revised_kva: number | null
      rule: string
      source: string
    } | null
  }
  recommended: { months_over: number; months_at_floor: number }
  change: {
    fee_rs: number | null
    fee_note: string | null
    fee_note_code?: string | null
    /** the tariff's limit on reductions (UPPCL, GERC), whatever the direction; null where there is none */
    reduce_lock_in?: {
      months: number; from: string; buyout: 'fixed_charge_on_cut' | 'minimum_charge_on_cut'
      buyout_months_max: number | null; free_pct: number; free_after_months: number | null; text: string; source: string
    } | null
    /** when the change takes effect, for the recommended direction (null on keep); `effect` is the English source line */
    effect: string | null
    effect_code?: string | null
    effect_params?: Record<string, number | number[]>
    effect_source?: string | null
    lowest_allowed_kva: number | null
    lowest_allowed_why: string | null
    lowest_allowed_why_code?: string | null
    lowest_allowed_params?: Record<string, number>
    source: string
  }
  /** the margin's parts when it is params.CD_HEADROOM_PCT (null when it is the profile's own) */
  headroom_basis?: { pf_planned: number; pf_billed_low: number; pf_part_pct: number; meter_class: string; meter_part_pct: number; source: string } | null
  sweep: Array<{ headroom_pct: number; recommended_kva: number; saving_rs_year: number }>
  curve: Array<{ cd_kva: number; year_rs: number; months_over: number; months_over_with_margin: number; allowed: boolean }>
  rule: string
  /** the rule as a code and its numbers (contract.recommend), for the locale key; `rule` stays the English source */
  rule_code?: string
  rule_params?: { step_kva: number; headroom_pct: number; sweep_low_pct: number; sweep_high_pct: number; assumptions: string[] }
  sources: Record<string, string>
  not_modelled: string[]
  /** parallel to not_modelled: one code per item */
  not_modelled_codes?: string[]
}

export type Apfc = {
  tariff_id: string
  billing_unit: 'kVAh' | 'kWh'
  months: number
  pf_mean: number
  /** where the starting PF comes from: the bills' own, or synthetic bills drawn around an assumed PF */
  pf_source: string
  pf_source_code: 'synthetic' | 'bills'
  /** the PF synthetic bills are drawn around; null for printed bills */
  pf_assumed: number | null
  peak_kw: number
  target_pf: number
  added_kvar: number
  capex_lakh: number
  capex_lakh_range: [number, number]
  saving_lakh_yr: number
  saving_lakh_yr_range: [number, number]
  payback_yr: number | null
  payback_yr_range: [number, number] | null
  demand_cut_rs: number
  pf_adjustment_cut_rs: number
  current_year_rs: number
  current_pf_adjustment_rs: number
  year_rs: number
  kwh_t_cut_pct: number
  in_package: boolean
  sweep: Array<{ target_pf: number; added_kvar: number; saving_lakh_yr: number; capex_lakh: number; payback_yr: number | null }>
  flag: boolean
  basis: string
  pf_clause: string
  sources: { target: string; price: string; sizing: string; cluster: string }
}
export type Lo = { low: number; high: number }
export type ClusterView = {
  cluster: string
  synthetic_units: string[]
  scale: Record<'units' | 'good_t_yr' | 'induction_share', Lo & { source: string }> & { evening_peak_zone: string }
  induction_good_t_yr: Lo
  rs_cr_yr: Lo
  evening_peak_mw: Lo & { zone: string }
  tco2_yr_flat: Lo
  tco2_yr_hourly_upside: Lo
  units: Record<string, { name: string; rs_t_saving: number; rs_t_saving_pct: Dist; kwh_t_saving: number; mw_per_mt_yr: number; shift: { zone: string; zone_hours: string; shifted_mw: number; usual_kw_in_zone: number; plan_kw_in_zone: number } }>
  definitions: Record<string, string>
  sources: Record<string, string>
  basis: string
  replan_node_limit: number | null
  /** value to the grid of the load moved (P13, views.cluster -> grid.cluster_value); null where no price set is sourced */
  grid?: GridValue | null
}
/** code + params word the label per language (grid.PRICE_SETS); `label` stays the English source text */
export type PriceSet = { rs_kwh: [number, number, number | null][]; label: string; source: string; code?: string; params?: Record<string, string | number> }
export type GridValue = {
  /** the conservative set leads; the others are shown beside it as a sensitivity */
  headline_set: string
  rs_cr_yr_by_price_set: Record<string, Lo>
  evening_mwh_yr: Lo & { start_h: number; end_h: number }
  reserve_window_mw: Lo & { start_h: number; end_h: number; usual_low: number; usual_high: number
    share_of_usual_pct: Lo | null; capacity_bound: number | null; capacity: string }
  price_sets: Record<string, PriceSet>
  proxy: { text: string; source: string; exchange_share_fy27_pct: number }
  unpriced: string
  losses: string
  reserve_window: { start_h: number; end_h: number; source: string }
  state_peak: { mw: number; date: string; time: string; source: string }
  co2_by_time: null
  not_claimed: { code: string; source: string; text: string }[]
  basis: string
  units: string[]
  sources: Record<string, string>
  /** typical-day basis vs the disturbed days' energy-line saving per tonne, per unit */
  basis_check?: Record<string, { name: string; typical_rs_t_saving: number | null; disturbed_rs_t_saving: number; ratio: number | null }>
}
export type Views = { synthetic: boolean; month: string; simulated: string; units: Record<string, { owner: OwnerCard; audit: Audit }>; cluster: ClusterView; definitions: Record<string, string>; sources: Record<string, string> }

export type Policy = {
  energy_rs_t_saving_pct: Dist
  kwh_t_saving_pct: Dist
  bill_rs_t_saving_pct: Dist
  days_short_pct: number
  replans_per_day: number
  replan_failure_share_pct: number
  late_min_per_day: number
  rs_t: number
  kwh_t: number
}
export type FleetUnit = {
  name: string
  cluster: string
  tariff_id: string
  synthetic: boolean
  profile: {
    good_t_month: number
    operating_days: number
    furnaces: { id: string; capacity_t: number; rated_kw: number; type: string; has_lid: boolean; supply: string }[]
    shifts: [string, string][]
    contract_demand_kva: number
    pf: number
    supplies: { id: string; kind: string; kw: number | null }[]
  }
  shop: { heats: number; melt_utilisation_pct: number; good_t_day: number }
  calibration: {
    status: string
    confidence: string
    reasons: string[]
    residual_pct: number
    fitted: Record<string, { value: number; low?: number; high?: number }>
  }
  disturbed_days: Record<'guard' | 'no_guard', { days: number; months: number; policies: Record<'usual' | 'plan' | 'replan', Policy> }>
  headline_guard: 'guard' | 'no_guard'
  benefit?: Benefit
}
export type Fleet = { synthetic: boolean; n_days: number; replan_node_limit?: number; units: Record<string, FleetUnit> }

/** Owner card from GET /units/{id}/savings: the API returns calibrate.savings at the top
 *  level plus the whole card under `card`; older mocks returned the card itself. */
export function ownerCardOf(resp: unknown): OwnerCard | null {
  const r = resp as { card?: OwnerCard; savings?: Savings }
  if (r?.card) return r.card
  if (r?.savings) return r as OwnerCard
  return null
}

/** A signed money string from the shell's formatter: "−Rs 0.4 L", never "Rs -0.4 L". */
export const signed = (v: number, fn: (x: number) => string) => (v < 0 ? `−${fn(-v)}` : fn(v))

/** Years with one decimal, or a dot when there is no payback. */
export const yrs = (num: (v: number, d?: number) => string, v: number | null | undefined, d = 1) => (v == null ? '·' : num(v, d))

/** results.json key of the tariff a unit runs on (the archetype's rows for that tariff). */
export function tariffKey(results: { tariffs: Record<string, { id: string }> }, tariffId: string): string | undefined {
  return Object.entries(results.tariffs).find(([, v]) => v.id === tariffId)?.[0]
}

/** One scale for every heat's bar: the day's largest value (used or expected) is the full track. Geometry only. */
export function heatScale(heats: { kwh_per_t: number; expected_kwh_per_t: number }[]): (v: number) => number {
  const top = Math.max(...heats.flatMap((x) => [x.kwh_per_t, x.expected_kwh_per_t]), 0)
  return (v: number) => (top > 0 ? (Math.max(v, 0) / top) * 100 : 0)
}
