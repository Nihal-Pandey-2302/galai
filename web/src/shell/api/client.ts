// One interface, two implementations: HTTP against the row 6 API (VITE_API_URL
// set), or a mock that serves the committed model outputs (data/fleet.json,
// data/results.json) and fixtures, so the app runs on a static host today.
// Method names follow the API paths in web/src/api/openapi.json.
import type {
  AuditOut, BillIn, BillOut, BillPatch, ScanOut, Calibration, HeatsOut, MeterOut, OnboardingForm, PlanIn, PlanOut, ReplanIn, SavingsOut, Session, ShareOut,
  TapIn, TapOut, TariffSummary, Unit, UnitSummary, WhatIfIn, WhatIfOut,
} from './types'

export type Id = number | string

export interface Api {
  mode: 'http' | 'mock'
  auth: {
    /** POST /auth/login */
    login(username: string, password: string): Promise<Session>
    logout(): Promise<void>
  }
  units: {
    list(): Promise<UnitSummary[]>
    get(id: Id): Promise<Unit>
    /** POST /units: the wizard's answers (fleet.onboard's form) -> unit, profile, provenance */
    create(form: OnboardingForm): Promise<Unit>
    bills: {
      list(id: Id): Promise<BillOut[]>
      /** POST /units/{id}/bills/pdf: the MSEDCL bill PDF from the consumer portal */
      upload(id: Id, pdf: File, extra?: { tonnage?: number; operating_days?: number }): Promise<BillOut>
      /** POST /units/{id}/bills: typed in, same fields as the printed bill */
      add(id: Id, entry: BillIn): Promise<BillOut>
      /** POST /bills/scan: one PDF or photos of the pages; text layer first, else Superlinked SIE */
      scan(files: File[]): Promise<ScanOut>
      /** GET /bills/scan/{id}: progress, then the read bill and its verdict */
      scanStatus(scanId: string): Promise<ScanOut>
      /** POST /units/{id}/bills/scan/{scanId}: keep the read bill on the unit */
      storeScan(id: Id, scanId: string, extra?: { tonnage?: number; operating_days?: number }): Promise<BillOut>
      /** PATCH /units/{id}/bills/{billId}: what the reader could not read; zone units rebuild the bill again */
      patch(id: Id, billId: Id, body: BillPatch): Promise<BillOut>
    }
    /** POST /units/{id}/meter: a 15-minute meter CSV (galai.meter.read_csv); whole months become bills */
    meter(id: Id, csv: File, stamp?: 'end' | 'start'): Promise<MeterOut>
    /** POST /units/{id}/calibrate */
    calibrate(id: Id): Promise<Calibration>
    /** GET /units/{id}/calibration: the latest */
    calibration(id: Id): Promise<Calibration>
    /** GET /units/{id}/savings: the owner's monthly check */
    savings(id: Id, month?: string): Promise<SavingsOut>
    /** GET /units/{id}/mv: the savings verification report (mv.report); views/proof/types.ts MvReport */
    mv(id: Id): Promise<Record<string, unknown>>
    /** GET /units/{id}/audit: benchmark, free-money flags, ECM ranking */
    audit(id: Id): Promise<AuditOut>
    /** GET /units/{id}/heats: measured heats from the meter and heat log (P10): a day, its month so far, the trend */
    heats(id: Id, q?: { date?: string; month?: string }): Promise<HeatsOut>
  }
  tariffs: { list(): Promise<TariffSummary[]> }
  plans: {
    /** POST /units/{id}/plans */
    create(unit: Id, body: PlanIn): Promise<PlanOut>
    /** today's or tomorrow's plan for a unit (create with that date) */
    forDay(unit: Id, day: 'today' | 'tomorrow'): Promise<PlanOut>
    get(planId: Id): Promise<PlanOut>
    /** POST /plans/{id}/replan */
    replan(planId: Id, body: ReplanIn): Promise<PlanOut>
    /** POST /plans/{id}/taps */
    tap(planId: Id, body: TapIn): Promise<TapOut>
  }
  share: {
    /** GET /share/{token}: the supervisor's view, no login */
    get(token: string): Promise<ShareOut>
    plan(token: string, body: PlanIn): Promise<PlanOut>
    replan(token: string, planId: Id, body: ReplanIn): Promise<PlanOut>
    tap(token: string, planId: Id, body: TapIn): Promise<TapOut>
  }
  rig: {
    state(): Promise<Record<string, unknown>>
    registers(): Promise<Record<string, unknown>>
    fault(body: Record<string, unknown>): Promise<Record<string, unknown>>
  }
  whatif(body: WhatIfIn): Promise<WhatIfOut>
  /** the simulator's outputs as published (data/results.json is a static asset in both modes) */
  results(): Promise<Record<string, unknown>>
  fleet(): Promise<Record<string, unknown>>
  /** cluster and grid view (row 9; data/views.json if present) */
  cluster(): Promise<Record<string, unknown>>
  /** GET /pilot: the simulated pilot (P17), per unit by follow-through level; status 'not_computed' until it has run */
  pilot(): Promise<Record<string, unknown>>
}

export const RIG_DEFAULT = 'http://127.0.0.1:8765'

export function rigBase(): string {
  try {
    return localStorage.getItem('galai.rig') ?? import.meta.env.VITE_RIG_URL ?? RIG_DEFAULT
  } catch {
    return import.meta.env.VITE_RIG_URL ?? RIG_DEFAULT
  }
}

/** Demo mode reads a local rig only once one is named (VITE_RIG_URL or a saved address): no localhost probes. */
export function rigChosen(): boolean {
  try { return !!import.meta.env.VITE_RIG_URL || localStorage.getItem('galai.rig') !== null } catch { return !!import.meta.env.VITE_RIG_URL }
}

/** YYYY-MM-DD for today or tomorrow, local time (IST on the shop floor) */
export function dateFor(day: 'today' | 'tomorrow', now = new Date()): string {
  const d = new Date(now)
  if (day === 'tomorrow') d.setDate(d.getDate() + 1)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

let resultsP: Promise<Record<string, unknown>> | null = null
let fleetP: Promise<Record<string, unknown>> | null = null
/** The committed model outputs, loaded on first use (code-split). */
export const staticResults = () => (resultsP ??= import('../../data/results.json').then((m) => m.default as Record<string, unknown>))
export const staticFleet = () => (fleetP ??= import('../../data/fleet.json').then((m) => m.default as Record<string, unknown>))
