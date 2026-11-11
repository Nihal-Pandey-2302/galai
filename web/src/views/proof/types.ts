// The proof pages (s18): the public bills checked line by line (demo/bill_check.json) and the
// savings verification report (GET /units/{id}/mv, or demo/units/<key>.mv.json). Shapes as
// `galai demo-data` and the API write them; the pages pick and format, they compute nothing.

export type Verdict = 'match' | 'as printed' | 'differs' | 'not printed'
export type OaStatus = 'reproduced' | 'rate as printed' | 'not reproduced'

export interface BillLine { line: string; printed: number | null; engine: number | null; diff: number | null; verdict: Verdict }
export interface OaLine { printed: number | null; model: number | null; diff: number | null; status: OaStatus; why: string }

export interface PublicBill {
  id: string
  kind: 'normal' | 'solar' | 'open_access'
  title: string
  source_url: string
  month: string
  tariff_id: string
  ok: boolean
  lines: BillLine[]
  inferred: { field: string; label: string }[]
  billing_demand: { billed_kva: number | null; inputs: Record<string, number | string | null> | null }
  warnings: string[]
  open_access?: { lines: Record<string, OaLine>; total: number | null; reproduced_rs: number; rate_as_printed_rs: number; not_reproduced_rs: number }
}

export interface BillCheck { precomputed?: boolean; sample?: boolean; public?: boolean; source?: string; bills: PublicBill[] }

export interface FitStats { n: number; p: number; dof: number; r2: number; cv_rmse_pct: number; nmbe_pct: number; rho: number; n_eff: number }

export interface MvMonth {
  month: string
  tariff_id: string
  tonnage: number
  operating_days: number
  actual: { kwh: number; units: number; rs: number; billing_demand_kva: number }
  baseline: { kwh: number; units: number; rs: number; billing_demand_kva: number }
  avoided: { kwh: number; units: number; rs: number; pct: number | null }
  per_t: { rs_actual: number; rs_baseline: number; kwh_actual: number; kwh_baseline: number }
  decomposition: { tod_shift_rs: number; tod_shift_rs_interval: number | null; demand_rs: number; demand_rs_interval: number | null; volume_and_other_rs: number }
}

export interface MvReport {
  title: string
  unit_id?: string
  unit_name?: string
  label?: string
  synthetic: boolean
  sample?: boolean
  precomputed?: boolean
  method: {
    name: string
    baseline_period: [string, string]
    reporting_period: [string, string]
    model: string
    fit: { kwh: FitStats; units: FitStats; rs: FitStats }
    uncertainty: string
    adjustments: { routine: string[]; non_routine: string[]; not_adjusted: string[] }
    sources: Record<string, string>
  }
  months: MvMonth[]
  total: {
    months: number; baseline_rs: number; actual_rs: number
    avoided_rs: number; avoided_rs_low: number; avoided_rs_high: number; avoided_pct: number | null
    avoided_kwh: number; avoided_kwh_low: number; avoided_kwh_high: number; confidence: number
    fsu_pct: number | null; fsu_68_pct: number | null
    tod_shift_rs: number; tod_shift_rs_low: number; tod_shift_rs_high: number
  }
  compliance: { code: string; ok: boolean; value: number | null; rule: string }[]
  invoice: {
    share: number; share_basis: string; avoided_rs: number; avoided_rs_lower_bound: number
    invoice_on: 'lower_bound' | 'point'; amount_due_rs: number; on_point_estimate_rs: number; on_lower_bound_rs: number
    lower_bound_confidence: number; lines: { month: string; avoided_rs: number; share_rs: number }[]; note: string
  }
  /** the demo only: the same months run the usual way, billed alike (what the interval should cover) */
  truth?: { avoided_rs: number; avoided_kwh?: number; how: string }
}
