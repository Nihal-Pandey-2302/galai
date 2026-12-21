// API shapes come from web/src/api/openapi.json (row 6's contract), generated
// into web/src/api/schema.d.ts by `npm run api:types`. Only what the contract
// leaves loose (the onboarding form, the Bill record) is written out here.
import type { components } from '../../api/schema'

type S = components['schemas']

export type Role = 'owner' | 'auditor' | 'supervisor' | 'public'
export type User = S['UserOut']
export type Session = S['LoginOut']

/** Fleet units carry their key in data/fleet.json (the API may add it as fleet_key). */
export type UnitSummary = S['UnitSummary'] & { fleet_key?: string | null }
export type Unit = S['UnitOut'] & { fleet_key?: string | null; form?: OnboardingForm }
export type BillOut = Omit<S['BillOut'], 'record'> & { record: BillRecord }
export type BillIn = S['BillIn']
export type Calibration = S['CalibrationOut']
export type TariffSummary = S['TariffSummary']
export type PlanIn = S['PlanIn']
export type PlanOut = S['PlanOut']
export type PlanBody = S['PlanBody']
export type HeatRow = S['HeatRow']
export type ReplanIn = S['ReplanIn']
export type TapIn = S['TapIn']
export type TapOut = S['TapOut']
export type ShareOut = S['ShareOut']
export type SavingsOut = S['SavingsOut']
export type AuditOut = S['AuditOut']
export type WhatIfIn = S['WhatIfIn']
export type WhatIfOut = S['WhatIfOut']
export type MeterOut = S['MeterOut']
export type HeatsOut = S['HeatsOut']
export type BillPatch = S['BillPatch']

/** How a bill was read (galai.bill_reader, row X2): record.read, and the reader's verdict. */
export interface ReadInfo {
  reader: 'pdftotext' | 'sie'
  ocr_model?: string | null
  extract_model?: string | null
  /** wall time of the read (live), ms */
  ms?: number | null
  /** the SIE time as recorded: slowest page (pages are read at once), then extraction and any second look */
  bill_ms?: number | null
  verified: boolean
  status: 'accepted' | 'flagged'
  repairs?: Repair[]
  completed_by_owner?: string[]
}
export interface Repair { field: string; read: number; used: number; why: string; total?: number }
export interface Verdict {
  status: 'accepted' | 'flagged'
  accepted: boolean
  reason: 'paisa match' | 'unread' | 'line differs' | 'not rebuilt'
  /** bill fields to check or type in */
  fields: string[]
  /** printed lines that the engine does not rebuild to the paisa */
  lines: Array<{ line: string; printed: number | null; model: number | null; diff: number | null }>
  error?: string
}
export interface ScanCall { kind: 'ocr' | 'extract' | 'look'; model: string; latency_ms: number | null; credits: number | null; usd: number | null }
/** GET /bills/scan/{id} */
export interface ScanOut {
  id: string
  status: 'reading' | 'done' | 'error'
  step: 'reading' | 'extracting' | 'done'
  page: number
  pages: number
  error: string | null
  files: string[]
  result: null | {
    record: BillRecord | null
    missing: string[]
    warnings: string[]
    reconcile: unknown
    verdict: Verdict
    read: { reader: 'pdftotext' | 'sie'; calls: ScanCall[]; ms: number; bill_ms?: number; credits?: number; usd?: number;
      ocr_model?: string; extract_model?: string; first_pass?: Verdict | null }
  }
}

/** "unknown" = the owner's "I don't know": the server takes the archetype default. */
export type Maybe<T> = T | 'unknown'

/** The onboarding wizard's answers: exactly the dict galai.fleet.onboard(form) takes (OnboardIn). */
export interface OnboardingForm {
  unit: { name: string; cluster: string; tariff_id: string }
  furnaces:
    | { count: number; capacity_t: number; rated_kw?: Maybe<number>; type?: Maybe<'thyristor' | 'igbt'>; has_lid?: boolean }
    | Array<{ id: string; capacity_t: number; rated_kw?: number; type?: 'thyristor' | 'igbt'; has_lid?: boolean; supply?: string }>
  supplies?: Array<{ id: string; kind: 'shared' | 'changeover'; kw?: number | null }>
  shop_floor?: {
    shifts?: Maybe<string[][]>
    mould_buffer_h?: Maybe<number>
    mould_cap_factor?: Maybe<number>
    mould_rate_t_h?: number
    mould_max_waiting_heats?: Maybe<number>
    grades?: Maybe<Array<{ name: string; share: number }>>
  }
  output: { good_t_month: number; operating_days?: Maybe<number> }
  bill?: { pf?: Maybe<number>; contract_demand_kva?: number }
  priors?: Partial<Record<'melt_kwh_per_t_liquid' | 'casting_yield' | 'base_kwh_per_good_t' | 'off_shift_kw', Maybe<number>>>
  planning_mode?: 'daily' | 'weekly'
}

/** field path -> where the value came from ("owner", "default (...)", "derived: ...", or a source) */
export type Provenance = Record<string, string>

/** galai.bill record (row 4). Zone keys are the tariff's zone labels. */
export interface BillRecord {
  month: string
  tariff_id: string | null
  billing_unit: 'kVAh' | 'kWh'
  kwh: number
  kvah: number | null
  rkvah_lag: number | null
  rkvah_lead: number | null
  zone_units: Record<string, number>
  zone_md_kva: Record<string, number | null>
  md_kva: number | null
  billing_demand_kva: number
  contract_demand_kva: number
  pf: number | null
  charges: Record<string, number>
  tonnage: number | null
  operating_days: number | null
  days?: number
  synthetic: boolean
  /** how the bill was read (row X2); absent on typed and synthetic bills */
  read?: ReadInfo
  /** the reader's one repair, when it was needed (a thousands comma read as a point) */
  repairs?: Repair[]
  /** zone figures read in a second look at the ToD chart (the OCR left it as a picture) */
  second_look?: { page: number; fields: string[]; values: Record<string, number> }
  source?: Record<string, string>
  warnings?: string[]
}

export class ApiError extends Error {
  code: string
  status: number
  /** seconds to wait before trying again (429) */
  retryAfter?: number
  constructor(code: string, message: string, status = 0, retryAfter?: number) {
    super(message)
    this.code = code
    this.status = status
    this.retryAfter = retryAfter
  }
}
