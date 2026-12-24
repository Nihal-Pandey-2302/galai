import type { Plan } from './types'

/** The plan's kWh per tonne against the usual day's, both from the evaluator (numbers.kwh_t and
 *  vs_usual.usual_kwh_t): 'same' within 0.05%, 'lower' below it, null above it or when the plan does not
 *  carry the usual day's (a re-plan, a plan recorded before the field). */
export const ENERGY_SAME_REL = 0.0005
export function energyVsUsual(p: Plan): 'same' | 'lower' | null {
  const u = p.vs_usual?.usual_kwh_t
  if (u == null || !(u > 0) || p.numbers.kwh_t == null) return null
  const rel = (p.numbers.kwh_t - u) / u
  return Math.abs(rel) < ENERGY_SAME_REL ? 'same' : rel < 0 ? 'lower' : null
}
