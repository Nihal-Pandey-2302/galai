// The onboarding wizard's model (docs/PRODUCT.md 3.1): what the owner answers,
// and the exact dict galai.fleet.onboard(form) takes (OnboardIn). An answer of
// "I don't know" is sent as "unknown" or left out, and the server fills the
// Kolhapur archetype's sourced value; provenanceOf() mirrors what the server
// reports for each field, for demo mode.
import type { BillIn, OnboardingForm, Provenance } from '../../../shell/api/types'

export const UNKNOWN = 'unknown' as const
export type Answer<T> = T | typeof UNKNOWN | ''

/** Clusters the deck names, and the tariff each one's units are on (docs/PRODUCT.md 6). */
export const CLUSTERS: Record<string, string> = {
  Kolhapur: 'msedcl/ht-ia/2026-04-01',
  Sangli: 'msedcl/ht-ia/2026-04-01',
  Rajkot: 'gerc/htp-i/2026-04-01',
  Belagavi: 'kerc/ht-2a/2026-04-01',
  Agra: 'uppcl/hv-2/2026-07-02',
  Coimbatore: 'tnerc/ht-ia/2025-07-01',
}

/** The archetype's values, shown as the default under each question (params.ARCHETYPE). */
export const DEFAULTS = {
  kw_per_t: 700,
  type: 'thyristor' as const,
  shift: ['07:00', '23:00'],
  operating_days: 300,
  pf: 0.95,
  mould_buffer_h: 1,
  mould_cap_factor: 1.2,
  mould_max_waiting_heats: 1.5,
  melt_kwh_per_t_liquid: 600,
  casting_yield: 0.65,
  base_kwh_per_good_t: 230,
  off_shift_kw: 0,
}

export interface WizardState {
  unit: { name: string; cluster: string; tariff_id: string }
  /** tonnage: good castings in the bill's month (a bill does not print it); blank = the monthly figure from step 5 */
  bill: { mode: 'pdf' | 'photo' | 'manual' | 'none'; file: File | null; photos?: File[]; entry: BillIn | null; pf: Answer<number>; cd: Answer<number>; tonnage: Answer<number> }
  furnaces: { count: number; capacity_t: Answer<number>; rated_kw: Answer<number>; type: Answer<'thyristor' | 'igbt'>; has_lid: boolean }
  /** can the furnaces melt at the same time (one shared supply), or one at a time (changeover)? */
  supply: { together: Answer<'yes' | 'no'>; kw: Answer<number> }
  shop: {
    shifts: string[][]
    shifts_unknown: boolean
    sg_share_pct: Answer<number>
    mould_buffer_h: Answer<number>
    mould_cap_factor: Answer<number>
    mould_max_waiting_heats: Answer<number>
  }
  output: { good_t_month: Answer<number>; operating_days: Answer<number> }
  priors: { melt_kwh_per_t_liquid: Answer<number>; casting_yield: Answer<number>; base_kwh_per_good_t: Answer<number>; off_shift_kw: Answer<number> }
}

export function initialState(): WizardState {
  return {
    unit: { name: '', cluster: 'Kolhapur', tariff_id: CLUSTERS.Kolhapur },
    bill: { mode: 'none', file: null, entry: null, pf: '', cd: '', tonnage: '' },
    furnaces: { count: 2, capacity_t: '', rated_kw: '', type: '', has_lid: false },
    supply: { together: '', kw: '' },
    shop: { shifts: [DEFAULTS.shift.slice()], shifts_unknown: false, sg_share_pct: '', mould_buffer_h: '', mould_cap_factor: '', mould_max_waiting_heats: '' },
    output: { good_t_month: '', operating_days: '' },
    priors: { melt_kwh_per_t_liquid: '', casting_yield: '', base_kwh_per_good_t: '', off_shift_kw: '' },
  }
}

const given = <T,>(v: Answer<T>): v is T => v !== '' && v !== UNKNOWN

/** Good castings for the bill's month: the owner's figure for that month, else the usual monthly tonnage
 * (calibration needs tonnage on a bill, and the bill does not print it). */
export function billTonnage(s: WizardState): number | undefined {
  if (given(s.bill.tonnage)) return s.bill.tonnage
  if (s.bill.mode === 'manual' && s.bill.entry?.tonnage != null) return s.bill.entry.tonnage
  return given(s.output.good_t_month) ? s.output.good_t_month : undefined
}

/** What the server gets: given answers as they are, "I don't know" as "unknown", blanks left out. */
export function toForm(s: WizardState): OnboardingForm {
  const ans = <T,>(v: Answer<T>): T | typeof UNKNOWN | undefined => (v === '' ? undefined : v)
  const furnaces: OnboardingForm['furnaces'] = {
    count: s.furnaces.count,
    capacity_t: s.furnaces.capacity_t as number,
    // onboard() reads rated_kw directly: "I don't know" is sent by leaving it out (0.7 MW per t)
    ...(given(s.furnaces.rated_kw) && { rated_kw: s.furnaces.rated_kw }),
    ...(s.furnaces.type !== '' && { type: s.furnaces.type }),
    has_lid: s.furnaces.has_lid,
  }
  const form: OnboardingForm = {
    unit: { name: s.unit.name.trim(), cluster: s.unit.cluster, tariff_id: s.unit.tariff_id },
    furnaces,
    output: { good_t_month: s.output.good_t_month as number },
  }
  if (s.furnaces.count > 1 && given(s.supply.together)) {
    form.supplies = [s.supply.together === 'yes'
      ? { id: 'S1', kind: 'shared', kw: given(s.supply.kw) ? s.supply.kw : null }
      : { id: 'S1', kind: 'changeover' }]
  } else if (s.furnaces.count === 1) {
    form.supplies = [{ id: 'S1', kind: 'changeover' }]
  }
  const shop: NonNullable<OnboardingForm['shop_floor']> = {}
  shop.shifts = s.shop.shifts_unknown ? UNKNOWN : s.shop.shifts.filter((x) => x[0] && x[1])
  if (given(s.shop.sg_share_pct)) {
    const sg = s.shop.sg_share_pct / 100
    shop.grades = sg > 0
      ? [{ name: 'Grey iron', share: Math.round((1 - sg) * 1e6) / 1e6 }, { name: 'SG iron', share: sg }]
      : [{ name: 'Grey iron', share: 1 }]
  } else if (s.shop.sg_share_pct === UNKNOWN) shop.grades = UNKNOWN
  for (const k of ['mould_buffer_h', 'mould_cap_factor', 'mould_max_waiting_heats'] as const) {
    const v = ans(s.shop[k])
    if (v !== undefined) shop[k] = v
  }
  form.shop_floor = shop
  const od = ans(s.output.operating_days)
  if (od !== undefined) form.output.operating_days = od
  const bill: NonNullable<OnboardingForm['bill']> = {}
  const pf = ans(s.bill.pf)
  if (pf !== undefined) bill.pf = pf
  if (given(s.bill.cd)) bill.contract_demand_kva = s.bill.cd
  if (Object.keys(bill).length) form.bill = bill
  const priors: NonNullable<OnboardingForm['priors']> = {}
  for (const k of Object.keys(s.priors) as Array<keyof WizardState['priors']>) {
    const v = ans(s.priors[k])
    if (v !== undefined) priors[k] = v
  }
  if (Object.keys(priors).length) form.priors = priors
  return form
}

/** Which fields each step must have before Next. */
export function errors(s: WizardState, step: number): string[] {
  const out: string[] = []
  if (step === 0) {
    if (!s.unit.name.trim()) out.push('unit.name')
    if (!s.unit.tariff_id) out.push('unit.tariff_id')
  }
  if (step === 1) {
    if (s.bill.mode === 'pdf' && !s.bill.file) out.push('bill.file')
    if (s.bill.mode === 'photo' && !s.bill.photos?.length) out.push('bill.photos')
    if (s.bill.mode === 'manual' && !s.bill.entry) out.push('bill.entry')
    if (given(s.bill.pf) && !(s.bill.pf > 0 && s.bill.pf <= 1)) out.push('bill.pf')
  }
  if (step === 2) {
    if (!(s.furnaces.count >= 1 && s.furnaces.count <= 6)) out.push('furnaces.count')
    if (!given(s.furnaces.capacity_t) || s.furnaces.capacity_t <= 0) out.push('furnaces.capacity_t')
    if (given(s.furnaces.rated_kw) && s.furnaces.rated_kw <= 0) out.push('furnaces.rated_kw')
  }
  if (step === 3) {
    if (!s.shop.shifts_unknown && !s.shop.shifts.some((x) => /^\d\d:\d\d$/.test(x[0]) && /^\d\d:\d\d$/.test(x[1]))) out.push('shop.shifts')
    if (given(s.shop.sg_share_pct) && (s.shop.sg_share_pct < 0 || s.shop.sg_share_pct > 100)) out.push('shop.sg_share_pct')
  }
  if (step === 4) {
    if (!given(s.output.good_t_month) || s.output.good_t_month <= 0) out.push('output.good_t_month')
    if (given(s.output.operating_days) && (s.output.operating_days < 50 || s.output.operating_days > 366)) out.push('output.operating_days')
  }
  return out
}

/** What the server will report for each field (fleet.onboard's second return), for demo mode. */
export function provenanceOf(form: OnboardingForm): Provenance {
  const out: Provenance = {}
  const mark = (path: string, v: unknown, fallback = 'default (Kolhapur archetype)') => {
    out[path] = v === undefined || v === UNKNOWN ? fallback : 'owner'
  }
  const f = form.furnaces
  if (!Array.isArray(f)) {
    mark('furnaces.type', f.type)
    mark('furnaces.rated_kw', f.rated_kw, 'default (0.7 MW per t)')
  }
  out.supplies = form.supplies ? 'owner' : 'default: one shared supply'
  out['output.good_t_month'] = 'owner'
  mark('output.operating_days', form.output.operating_days)
  mark('shop_floor.shifts', form.shop_floor?.shifts)
  mark('shop_floor.grades', form.shop_floor?.grades)
  mark('shop_floor.mould_buffer_h', form.shop_floor?.mould_buffer_h)
  mark('shop_floor.mould_cap_factor', form.shop_floor?.mould_cap_factor)
  mark('shop_floor.mould_max_waiting_heats', form.shop_floor?.mould_max_waiting_heats)
  mark('bill.pf', form.bill?.pf)
  out['bill.contract_demand_kva'] = form.bill?.contract_demand_kva !== undefined
    ? 'owner (bill)' : 'derived: (melt supply kW + base kW) / PF, rounded up to 50 kVA'
  for (const k of ['melt_kwh_per_t_liquid', 'casting_yield', 'base_kwh_per_good_t', 'off_shift_kw', 'cold_start_frac',
    'cold_gap_h', 'holding_frac', 'max_hold_min', 'tap_recharge_min'] as const) {
    mark(`priors.${k}`, (form.priors as Record<string, unknown> | undefined)?.[k])
  }
  return out
}
