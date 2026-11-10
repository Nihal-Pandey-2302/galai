// Where each value of a unit's model came from, in plain words. The server's
// provenance (galai.fleet.onboard's second return) says "owner", "derived:
// ...", "default (Kolhapur archetype, params.ARCHETYPE 'key')" or, for the
// synthetic fleet, the source itself. Archetype defaults are either taken from
// a published audit or an ASSUMPTION; which is which follows the labels in
// sim/src/galai/params.py.

export type Kind = 'entered' | 'synthetic' | 'source' | 'derived' | 'assumed'

/** Archetype defaults with a published source (params.ARCHETYPE comments). */
const SOURCED_DEFAULTS = new Set([
  'furnaces.type', 'furnaces.rated_kw', 'priors.melt_kwh_per_t_liquid', 'priors.casting_yield',
  'priors.cold_start_frac', 'priors.tap_recharge_min',
])
/** Archetype values worked out from other values (DERIVED in params.ARCHETYPE). */
const DERIVED_DEFAULTS = new Set(['priors.base_kwh_per_good_t'])

export function kindOf(key: string, value: string, synthetic: boolean): Kind {
  const v = value.trim()
  if (/^owner\b/.test(v)) return synthetic ? 'synthetic' : 'entered'
  if (/^derived/.test(v) || DERIVED_DEFAULTS.has(key) && v.startsWith('default')) return 'derived'
  if (v.startsWith('default')) return SOURCED_DEFAULTS.has(key) ? 'source' : 'assumed'
  if (/ASSUMPTION|NOT FOUND/.test(v)) return 'assumed'
  return 'source'
}

export const KIND_ORDER: Kind[] = ['entered', 'synthetic', 'source', 'derived', 'assumed']
