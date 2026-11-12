// Typed access to the simulator output (data/results.json, copied in by `npm run data`).
import raw from '../../data/results.json'

export type TariffKey = 'msedcl' | 'tnerc'
export type Code = 'B1' | 'B2' | 'R1' | 'I1' | 'I2' | 'I2c' | 'I3'

export interface Scenario {
  code: Code
  name: string
  group: string
  window: [number, number][]
  shift_offset_h: number
  cost: number
  kwh: number
  cost_t: number
  kwh_t: number
  co2_t: number
  co2_flat_t: number
  peak_kva: number
  cold_starts: number
  extra_cost_lakh: number
  ecm_capex_lakh: number
  starts: [number, number][]
  load_kw: number[]
  billing_demand_kva: number
  annual_cost_lakh: number
  annual_energy_cost_lakh: number
  annual_mwh: number
  annual_tco2_flat: number
  cost_t_vs_B2_pct: number
  kwh_t_vs_B2_pct: number
  co2_t_vs_B2_pct: number
  co2_flat_t_vs_B2_pct: number
  net_saving_lakh_vs_B2: number
  payback_yr: number | null
}

export interface Band { start_h: number; end_h: number; frac: number }

export interface Results {
  msedcl: Scenario[]
  tnerc: Scenario[]
  sensitivity: Record<string, number | string>[]
  utilisation: { tpa: number; feasible: boolean; util_pct: number; I1_cost_pct: number; R1_cost_pct: number; I1_net_lakh: number }[]
  legacy_check: Record<string, number>
  cluster: Record<string, number>
  shop: {
    good_t_day: number; heats: number; heat_kwh: number; power_slots: number; cycle_slots: number
    base_kw: number; n_furnaces: number; cold_start_kwh: number; pf: number
    contract_demand_kva: number; operating_days: number; mould_buffer_slots: number; mould_cap_factor: number
  }
  params: Record<string, unknown>
  ecm_ranking: { name: string; capex_lakh: number; saving_lakh_yr: number; kwh_t_saving_pct: number; payback_yr: number | null }[]
  tariffs: Record<TariffKey, { name: string; bands: Band[]; energy_charge: number; wheeling: number; unit: string }>
  benchmark: { sec_total_cluster_kwh_t: [number, number]; sec_melt_cluster_kwh_t: [number, number]; furnace_kwh_kg: { thyristor: number; igbt: number }; src: string }
  sources: Record<string, string>
  grid_co2: { weighted_avg_tco2_mwh: number; operating_margin: number; version: string; year: string; source: string }
  price_msedcl: number[]
  price_tnerc: number[]
}

export const R = raw as unknown as Results

export const scenario = (t: TariffKey, code: Code): Scenario => R[t].find((s) => s.code === code)!

export const SLOTS = 96

/** Measure names come from params.py; show arrows as arrows. */
export const pretty = (s: string) => s.replace('->', '→')

/** "09:15" for a 15-minute slot index; wraps past midnight. */
export const slotTime = (slot: number) => {
  const m = (((slot % SLOTS) + SLOTS) % SLOTS) * 15
  return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
}

export const bandAt = (t: TariffKey, slot: number): Band => {
  const h = ((slot % SLOTS) + SLOTS) % SLOTS / 4
  return R.tariffs[t].bands.find((b) => b.start_h <= h && h < b.end_h)!
}

export type BandKind = 'rebate' | 'normal' | 'peak'
export const bandKind = (b: Band): BandKind => (b.frac < -0.001 ? 'rebate' : b.frac > 0.001 ? 'peak' : 'normal')

/** Heats in time order, each with its tap slot, mould batch and band. */
export interface Heat {
  n: number
  furnace: number
  start: number
  tap: number
  band: BandKind
  cold: boolean
}

export const heats = (t: TariffKey, s: Scenario): Heat[] => {
  const ps = R.shop.power_slots
  const sorted = [...s.starts].sort((a, b) => a[1] - b[1] || a[0] - b[0])
  // a heat is cold if its furnace sat idle >= 2 h (8 slots) since its last cycle ended
  // (the day wraps: a furnace's first heat follows its last heat of the previous day)
  const lastEnd: Record<number, number> = {}
  const lastByF: Record<number, number> = {}
  for (const [f, st] of sorted) lastByF[f] = st
  return sorted.map(([f, st], i) => {
    const prevEnd = lastEnd[f] ?? lastByF[f] + R.shop.cycle_slots - SLOTS
    const cold = st - prevEnd >= 8
    lastEnd[f] = st + R.shop.cycle_slots
    // a heat's band is where most of its draw falls
    const kinds = Array.from({ length: ps }, (_, k) => bandKind(bandAt(t, st + k)))
    const band = (['peak', 'rebate', 'normal'] as BandKind[]).find((k) => kinds.filter((x) => x === k).length * 2 > ps) ?? kinds[0]
    return { n: i + 1, furnace: f, start: st, tap: st + ps, band, cold }
  })
}

/** Rs per month the ToD bands add (surcharge, positive) or give back (rebate, negative). */
export const todMoney = (t: TariffKey, s: Scenario) => {
  const tr = R.tariffs[t]
  const days = R.shop.operating_days / 12
  const billed = (kw: number) => (kw * 0.25) / (tr.unit === 'kVAh' ? R.shop.pf : 1)
  let surcharge = 0
  let rebate = 0
  s.load_kw.forEach((kw, i) => {
    const b = bandAt(t, i)
    const rs = billed(kw) * tr.energy_charge * b.frac * days
    if (rs > 0) surcharge += rs
    else rebate -= rs
  })
  return { surcharge, rebate }
}

const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
const inr1 = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1, minimumFractionDigits: 1 })
export const fmt = {
  rs: (v: number) => `₹${inr.format(v)}`,
  n: (v: number) => inr.format(v),
  lakh: (v: number) => `₹${inr1.format(v)} L`,
  capex: (v: number) => `₹${new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(v)} L`,
  pct: (v: number) => `${inr1.format(v)}%`,
  one: (v: number) => inr1.format(v),
}
