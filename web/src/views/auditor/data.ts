// Data hooks for the auditor views (row 9); kept apart from the components for fast refresh.
import { useEffect } from 'react'
import { useApi, useLoad, useUnit } from '../../shell'
import type { Audit, Fleet, FleetUnit } from './lib'

/** Audit (GET /units/{id}/audit) and, for the synthetic fleet units, fleet.json's
 *  calibration and disturbed days. Nothing is computed here. */
export function useAuditData(unitParam: string) {
  const api = useApi()
  const unit = useUnit(unitParam)
  const audit = useLoad(() => api.units.audit(unitParam) as Promise<unknown> as Promise<Audit>, [api, unitParam])
  const fleet = useLoad(() => api.fleet() as Promise<unknown> as Promise<Fleet>, [api])
  const key = unit.data?.fleet_key ?? (fleet.data?.units[unitParam] ? unitParam : undefined)
  const f: FleetUnit | undefined = key ? fleet.data?.units[key] : undefined
  // the full audit runs in the background (up to ~30 s): ask again until it is done
  const computing = audit.data?.status === 'computing'
  useEffect(() => {
    if (!computing) return
    const id = setTimeout(audit.reload, 3000)
    return () => clearTimeout(id)
  }, [computing, audit])
  return { unit, audit, fleet, f, loading: unit.loading || (audit.loading && !audit.data) || fleet.loading, error: audit.error ?? unit.error }
}

/** Locale key of a retrofit measure (params.ECM names). */
export const ecmKey = (name: string) => (name.includes('IGBT') ? 'igbt' : name.includes('lid') ? 'lid' : name.includes('VFD') ? 'vfd' : 'other')
