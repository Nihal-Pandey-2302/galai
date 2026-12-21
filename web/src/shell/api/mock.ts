// Demo mode without a server: the committed model outputs (data/fleet.json,
// data/results.json, copied in by `npm run data`) and fixture files, in the
// API's shapes (web/src/api/openapi.json). Units a visitor onboards are kept in
// this browser only. Anything that needs the model to run (reading a bill PDF,
// calibrating a new unit, planning without a fixture) answers
// ApiError('needs_server').
import { dateFor, rigBase, rigChosen, staticFleet, staticResults, type Api, type Id } from './client'
import {
  ApiError, type BillIn, type BillOut, type BillRecord, type Calibration, type OnboardingForm, type PlanOut,
  type Session, type TariffSummary, type Unit, type UnitSummary,
} from './types'
import { provenanceOf } from '../../views/shell/onboarding/form'
import { demoHeats, demoIndex, demoMv, demoPilot, demoRig, demoUnit, frameIndex, rigRegisters, rigState } from '../demo'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = Record<string, any>

const fixtures = import.meta.glob<Json>('../../fixtures/**/*.json', { import: 'default' })
const optional = import.meta.glob<Json>('../../data/views.json', { import: 'default' })

export const DEMO_PASSWORD = 'galai-demo'   // row 6's seed (GALAI_DEMO_PASSWORD)
export const DEMO_ACCOUNTS: Record<string, { id: number; name: string; role: 'owner' | 'auditor' }> = {
  'auditor@demo': { id: 1, name: 'Demo auditor', role: 'auditor' },
  'owner@demo': { id: 2, name: 'Demo owner', role: 'owner' },
}
/** The owner account owns the Kolhapur medium unit (row 6's seed). */
const OWNER_UNIT = 'kolhapur_medium'

interface Stored { id: number; form: OnboardingForm; bills: BillOut[]; created: string }
const KEY = 'galai.mock.units'
function stored(): Stored[] {
  try { return JSON.parse(localStorage.getItem(KEY) ?? '[]') } catch { return [] }
}
function save(xs: Stored[]) {
  try { localStorage.setItem(KEY, JSON.stringify(xs)) } catch { /* storage blocked: lost on reload */ }
}

const needsServer = (what: string) =>
  new ApiError('needs_server', `${what} runs on the Galai server, which this demo is not connected to.`)

function furnacesLabel(p: Json | null, form?: OnboardingForm): string {
  const fs: Json[] = p?.furnaces ?? (Array.isArray(form?.furnaces) ? form!.furnaces : [])
  if (fs.length) {
    const sizes = [...new Set(fs.map((f) => f.capacity_t))]
    return sizes.length === 1 ? `${fs.length} x ${sizes[0]} t` : fs.map((f) => `${f.capacity_t} t`).join(' + ')
  }
  const f = form?.furnaces as Json | undefined
  return f ? `${f.count} x ${f.capacity_t} t` : ''
}

async function fleetUnits(): Promise<Array<[string, Json]>> {
  return Object.entries((await staticFleet()).units as Json)
}

function fleetSummary(id: number, key: string, u: Json): UnitSummary {
  const bills: Json[] = u.year?.bills ?? []
  const last = bills[bills.length - 1]
  return {
    id, fleet_key: key, name: u.name, cluster: u.cluster, tariff_id: u.tariff_id, synthetic: true,
    owner_id: key === OWNER_UNIT ? 2 : null, auditor_id: 1, planning_mode: 'daily',
    furnaces: furnacesLabel(u.profile), good_t_month: u.profile?.good_t_month ?? 0,
    rs_t: last?.tonnage ? last.charges.total / last.tonnage : null,
    kwh_t: last?.tonnage ? last.kwh / last.tonnage : null,
    melt_utilisation_pct: u.shop?.melt_utilisation_pct ?? null,
    calibration_confidence: u.calibration?.confidence ?? null, bills: bills.length,
    status: u.calibration?.status === 'done' ? 'calibrated' : 'needs bills',
  }
}

function storedSummary(s: Stored): UnitSummary {
  return {
    id: s.id, fleet_key: null, name: s.form.unit.name, cluster: s.form.unit.cluster, tariff_id: s.form.unit.tariff_id,
    synthetic: false, owner_id: null, auditor_id: 1, planning_mode: s.form.planning_mode ?? 'daily',
    furnaces: furnacesLabel(null, s.form), good_t_month: s.form.output.good_t_month, rs_t: null, kwh_t: null,
    melt_utilisation_pct: null, calibration_confidence: null, bills: s.bills.length,
    status: 'needs bills',
  }
}

async function billingUnit(tariffId: string | null | undefined): Promise<'kVAh' | 'kWh'> {
  if (!tariffId) return 'kVAh'
  const lib = (await staticResults()).tariff_library as Json
  return lib?.[tariffId]?.billing_unit === 'kWh' ? 'kWh' : 'kVAh'
}

/** The same checks as galai.bill.bill_record: the zones add up to the bill's total. */
export async function billFromEntry(e: BillIn, tariffId: string | null): Promise<BillRecord> {
  const unit = await billingUnit(e.tariff_id ?? tariffId)
  const zones = e.zone_units as Record<string, number>
  const units = Object.values(zones).reduce((a, b) => a + b, 0)
  const kvah = e.kvah ?? (unit === 'kVAh' ? units : null)
  const ref = unit === 'kVAh' ? (kvah ?? units) : e.kwh
  if (Math.abs(units - ref) > Math.max(1, 0.001 * ref)) {
    throw new ApiError('zones_dont_add_up', `zone units add up to ${Math.round(units)}, the bill's total is ${Math.round(ref)}`)
  }
  const md = (e.zone_md_kva ?? {}) as Record<string, number | null>
  const mds = Object.values(md).filter((v): v is number => typeof v === 'number')
  return {
    month: e.month, tariff_id: e.tariff_id ?? tariffId, billing_unit: unit, kwh: e.kwh, kvah,
    rkvah_lag: null, rkvah_lead: null, zone_units: zones, zone_md_kva: md, md_kva: mds.length ? Math.max(...mds) : null,
    billing_demand_kva: e.billing_demand_kva, contract_demand_kva: e.contract_demand_kva,
    pf: kvah ? e.kwh / kvah : null, charges: (e.charges ?? {}) as Record<string, number>,
    tonnage: e.tonnage ?? null, operating_days: e.operating_days ?? null, synthetic: false,
  }
}

async function fixture(...names: string[]): Promise<Json | null> {
  for (const n of names) {
    const k = Object.keys(fixtures).find((p) => p.endsWith(`/${n}`))
    if (k) return fixtures[k]()
  }
  return null
}

async function views(): Promise<Json | null> {
  const k = Object.keys(optional)[0]
  return k ? optional[k]() : null
}

export function mockApi(): Api {
  async function all(): Promise<Array<{ s: UnitSummary; fleet?: Json; own?: Stored }>> {
    const fl = (await fleetUnits()).map(([key, u], i) => ({ s: fleetSummary(i + 1, key, u), fleet: u }))
    return [...fl, ...stored().map((own) => ({ s: storedSummary(own), own }))]
  }
  async function find(id: Id) {
    const x = (await all()).find((r) => String(r.s.id) === String(id) || r.s.fleet_key === String(id))
    if (!x) throw new ApiError('not_found', `No unit ${id}.`, 404)
    return x
  }
  async function planFor(unit: Id, day: 'today' | 'tomorrow'): Promise<PlanOut> {
    const { s } = await find(unit)
    const d = s.fleet_key ? await demoUnit(s.fleet_key).catch(() => null) : null     // the precomputed demo
    if (d) return d[day] as PlanOut
    const p = await fixture(`${s.fleet_key}.${day}.json`, `${day}.json`)
    if (p) return p as PlanOut
    throw needsServer('Planning')
  }

  const api: Api = {
    mode: 'mock',
    auth: {
      login: async (username, password) => {
        const a = DEMO_ACCOUNTS[username.trim().toLowerCase()]
        if (!a || password !== DEMO_PASSWORD) throw new ApiError('bad_login', 'Wrong username or password.', 401)
        const s: Session = { token: `mock:${username}`, user: { id: a.id, username, name: a.name, role: a.role, synthetic: true } }
        return s
      },
      logout: async () => {},
    },
    units: {
      list: async () => (await all()).map((r) => r.s),
      get: async (id) => {
        const r = await find(id)
        if (r.fleet) return { ...r.s, profile: r.fleet.profile, provenance: r.fleet.provenance, share_token: `demo-${r.s.fleet_key}` } as Unit
        const own = r.own!
        return { ...r.s, profile: {}, provenance: provenanceOf(own.form), share_token: null, form: own.form } as Unit
      },
      create: async (form) => {
        const xs = stored()
        const s: Stored = { id: 100 + xs.length + 1, form, bills: [], created: new Date().toISOString() }
        save([...xs, s])
        return { ...storedSummary(s), profile: {}, provenance: provenanceOf(form), share_token: null, form } as Unit
      },
      bills: {
        list: async (id) => {
          const r = await find(id)
          if (r.fleet) {
            return (r.fleet.year.bills as BillRecord[]).map((b, i): BillOut => ({
              id: i + 1, unit_id: Number(r.s.id), month: b.month, source: 'synthetic', synthetic: true, record: b,
              missing: [], warnings: [], reconcile: null,
            }))
          }
          return r.own!.bills
        },
        upload: async () => { throw needsServer('Reading a bill PDF') },
        scan: async () => { throw needsServer('Reading a bill photo') },
        scanStatus: async () => { throw needsServer('Reading a bill photo') },
        storeScan: async () => { throw needsServer('Reading a bill photo') },
        patch: async () => { throw needsServer('Editing a bill') },
        add: async (id, entry) => {
          const xs = stored()
          const s = xs.find((x) => String(x.id) === String(id))
          if (!s) throw new ApiError('read_only', 'The synthetic fleet units are read-only in the demo.', 403)
          const record = await billFromEntry(entry, s.form.unit.tariff_id)
          const out: BillOut = {
            id: s.bills.length + 1, unit_id: s.id, month: record.month, source: 'manual', synthetic: false, record,
            missing: [], warnings: [], reconcile: null,
          }
          s.bills = [...s.bills.filter((b) => b.month !== out.month), out].sort((a, b) => a.month.localeCompare(b.month))
          save(xs)
          return out
        },
      },
      meter: async () => { throw needsServer('Reading a meter export') },
      calibrate: async (id) => api.units.calibration(id),
      calibration: async (id) => {
        const r = await find(id)
        const c = r.fleet?.calibration
        if (c?.status === 'done') {
          return { id: 1, unit_id: Number(r.s.id), bills: [], pattern: {}, checks: [], seconds: 0, ...c } as Calibration
        }
        throw needsServer('Calibration')
      },
      mv: async (id) => {
        // the static demo's precomputed report; ?proof=sample: the tests' case (fixtures/proof, make.py)
        const { s } = await find(id)
        const d = s.fleet_key ? await demoMv(s.fleet_key).catch(() => null) : null
        if (d) return d
        if (new URLSearchParams(location.hash.split('?')[1] ?? '').get('proof') === 'sample')
          return { ...(await import('../../fixtures/proof/mv.json')).default, sample: true } as Record<string, unknown>
        throw needsServer('The savings verification report')
      },
      savings: async (id) => {
        const { s } = await find(id)
        // GET /units/{id}/savings: calibrate.savings at the top level, row 9's owner card under `card`
        const owner = (await views())?.units?.[s.fleet_key ?? '']?.owner
        if (owner) return { ...owner.savings, card: owner }
        throw needsServer('The monthly check')
      },
      audit: async (id) => {
        const { s } = await find(id)
        const audit = (await views())?.units?.[s.fleet_key ?? '']?.audit
        if (audit) return audit
        throw needsServer('The audit')
      },
      heats: async (id) => {
        // the static demo holds one measured day per fleet unit (demo/heats/<key>.json, listed in index.json);
        // a unit without one has no heat data here, the same answer the API gives (no fetch of a missing file)
        const { s } = await find(id)
        const file = s.fleet_key ? (await demoIndex()).units?.[s.fleet_key]?.heats : null
        if (file && s.fleet_key) return (await demoHeats(s.fleet_key)) as never
        return { status: 'no_heat_data', reason: 'not in this demo', synthetic: true, date: null, month: '', meter: null, meter_min: null,
          log_fields: [], heats: [], heats_day: null, month_summary: null, trend: null, thresholds: null, fitted_on: null, sources: {} } as never
      },
    },
    tariffs: {
      list: async () => Object.values((await staticResults()).tariff_library as Json).map((t: Json): TariffSummary => ({
        id: t.id, name: t.name, discom: t.discom, state: t.state, effective_from: t.effective_from,
        billing_unit: t.billing_unit,
      })),
    },
    plans: {
      create: async (unit, body) => planFor(unit, body.date && body.date > dateFor('today') ? 'tomorrow' : 'today'),
      forDay: planFor,
      get: async (id) => {
        const p = await fixture(`plan-${id}.json`)
        if (p) return p as PlanOut
        throw needsServer('Planning')
      },
      replan: async (id, body) => {
        // the precomputed demo holds one re-plan per scripted fault, for plans "<key>-today"
        const key = String(id).replace(/-(today|tomorrow)$/, '')
        const d = await demoUnit(key).catch(() => null)
        const kinds = (body.changes as Array<{ kind: string }>).map((c) => (c.kind === 'furnace_down' ? 'furnace_trip' : c.kind))
        const r = d?.replans.find((x) => kinds.includes(x.fault) && x.plan)
        if (r) return r.plan as PlanOut
        const p = await fixture(`plan-${id}.replan.json`, 'replan.json')
        if (p) return p as PlanOut
        throw needsServer('Re-planning')
      },
      tap: async () => { throw needsServer('The tap log') },
    },
    share: {
      get: async (token) => {
        const key = token.replace(/^demo-/, '')
        const { s } = await find(key)
        const day = (d: 'today' | 'tomorrow') => planFor(key, d).catch(() => null)
        return { unit: s, today: await day('today'), tomorrow: await day('tomorrow'), tariff_bands: [] }
      },
      plan: async (token, body) => api.plans.create(token.replace(/^demo-/, ''), body),
      replan: async (_t, id, body) => api.plans.replan(id, body),
      tap: async () => { throw needsServer('The tap log') },
    },
    rig: {
      // a running local rig if there is one, else the precomputed scripted day played back
      state: async () => {
        if (rigChosen()) {
          try { return await (await fetch(`${rigBase()}/state`, { signal: AbortSignal.timeout(1500) })).json() } catch { /* none */ }
        }
        const rig = await demoRig('kolhapur_medium')
        return rigState(rig, frameIndex(rig))
      },
      registers: async () => {
        if (rigChosen()) {
          try { return await (await fetch(`${rigBase()}/registers`, { signal: AbortSignal.timeout(1500) })).json() } catch { /* none */ }
        }
        const rig = await demoRig('kolhapur_medium')
        return { registers: rigRegisters(rig, frameIndex(rig)), precomputed: true }
      },
      fault: async (body) => (await fetch(`${rigBase()}/fault`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      })).json(),
    },
    whatif: async () => { throw needsServer('What-if') },
    results: () => staticResults(),
    fleet: () => staticFleet(),
    cluster: async () => {
      const v = await views()
      if (v?.cluster) return v.cluster
      throw needsServer('The cluster view')
    },
    pilot: async () => {
      // index.json names the pilot file once `galai pilot` has run (null before): no fetch of a missing file
      const ix = await demoIndex()
      return ix.pilot ? { status: 'ok', ...(await demoPilot(ix.pilot)) } : { status: 'not_computed', synthetic: true, units: {} }
    },
  }
  return api
}
