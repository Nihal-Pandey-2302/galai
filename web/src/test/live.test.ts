// @vitest-environment node
// Against a running row 6 API: GALAI_API_URL=http://127.0.0.1:8000 npm test
// Skipped otherwise. Drives the web client through the flow a new unit takes.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { httpApi } from '../shell/api/http'
import { initialState, toForm } from '../views/shell/onboarding/form'

const URL = process.env.GALAI_API_URL
const PASSWORD = process.env.GALAI_DEMO_PASSWORD ?? 'galai-demo'

describe.skipIf(!URL)('live API', () => {
  let token: string | null = null
  const api = httpApi(URL ?? '', () => token)

  it('signs in, lists the fleet, onboards, bills, calibrates and plans', async () => {
    const s = await api.auth.login('auditor@demo', PASSWORD)
    token = s.token
    expect(s.user.role).toBe('auditor')

    const units = await api.units.list()
    expect(units.length).toBeGreaterThanOrEqual(5)
    expect(units.filter((u) => u.synthetic).length).toBeGreaterThanOrEqual(5)
    const fleetUnit = units.find((u) => u.synthetic && u.status === 'calibrated') ?? units[0]
    const full = await api.units.get(fleetUnit.id)
    expect(full.profile).toBeTruthy()
    expect(Object.keys(full.provenance).length).toBeGreaterThan(5)

    const w = initialState()
    w.unit.name = `Wizard test ${Date.now()}`
    w.furnaces.capacity_t = 1
    w.supply.together = 'yes'
    w.output.good_t_month = 240
    const unit = await api.units.create(toForm(w))
    expect(unit.name).toBe(w.unit.name)
    expect(unit.status).toBe('needs bills')
    expect(unit.provenance['furnaces.rated_kw']).toMatch(/^default/)
    expect(unit.provenance['output.good_t_month']).toBe('owner')

    // the public Dec 2025 MSEDCL bill's lines (sim/tests/test_tariff.py), as typed in
    const bill = await api.units.bills.add(unit.id, {
      month: '2025-12', kwh: 20128, kvah: 21121, tariff_id: 'msedcl/ht-ia/2025-07-01',
      zone_units: { A: 3874, B: 2634, C: 7825, D: 6788 }, billing_demand_kva: 210, contract_demand_kva: 280,
      tonnage: 20, operating_days: 25,
    })
    expect(bill.record.zone_units.C).toBe(7825)

    const cal = await api.units.calibrate(unit.id)
    expect(['high', 'medium', 'low']).toContain(cal.confidence)
    expect(cal.fitted).toBeTruthy()

    const plan = await api.plans.forDay(fleetUnit.id, 'tomorrow')
    expect(plan.plan.heats.length).toBeGreaterThan(0)
    expect(typeof plan.plan.solver.proven_optimal).toBe('boolean')

    const tariffs = await api.tariffs.list()
    expect(tariffs.map((x) => x.id)).toContain('msedcl/ht-ia/2026-04-01')
  }, 60_000)

  it('reads the public MSEDCL bill PDF', async () => {
    token ??= (await api.auth.login('auditor@demo', PASSWORD)).token
    const w = initialState()
    w.unit.name = `PDF test ${Date.now()}`
    w.furnaces.capacity_t = 1
    w.output.good_t_month = 240
    const unit = await api.units.create(toForm(w))
    const pdf = readFileSync(join(__dirname, '../../../sim/tests/fixtures/bills/msedcl_ht-ia_2025-12.pdf'))
    const out = await api.units.bills.upload(unit.id, new File([pdf], 'bill.pdf', { type: 'application/pdf' }), { tonnage: 20 })
    expect(out.month).toBe('2025-12')
    expect(out.record.kvah).toBe(21121)
    expect(out.record.zone_units).toEqual({ A: 3874, B: 2634, C: 7825, D: 6788 })
    expect(out.record.charges.total).toBeCloseTo(354798.96, 2)
    const rec = out.reconcile as { ok: boolean; lines: Record<string, { diff: number }> }
    expect(rec.ok).toBe(true)
    expect(Object.values(rec.lines).every((l) => Math.abs(l.diff) <= 0.01)).toBe(true)
  }, 60_000)

  it('imports a meter CSV: whole months become bills', async () => {
    token ??= (await api.auth.login('auditor@demo', PASSWORD)).token
    const w = initialState()
    w.unit.name = `Meter test ${Date.now()}`
    w.furnaces.capacity_t = 1
    w.output.good_t_month = 240
    const unit = await api.units.create(toForm(w))
    const csv = readFileSync(join(__dirname, '../../../data/fleet/kolhapur_medium_meter_2025-04.csv'))
    const out = await api.units.meter(unit.id, new File([csv], 'meter.csv', { type: 'text/csv' }))
    expect(out.slots).toBe(31 * 96)         // the sample holds 31 days: April and 1 May
    expect(out.has_kvah).toBe(true)
    // every month the readings touch is listed; only whole months are billed
    expect(out.months.map((m) => (m as { month: string }).month)).toEqual(['2025-04', '2025-05'])
    expect(out.bills.map((b) => (b as { month: string }).month)).toEqual(['2025-04'])
  }, 60_000)

  it('a token the server does not know signs the user out', async () => {
    let expired = 0
    const stale = httpApi(URL ?? '', () => 'not-a-token', () => { expired++ })
    await expect(stale.units.list()).rejects.toMatchObject({ code: 'expired', status: 401 })
    expect(expired).toBe(1)
  })

  it('rejects a wrong password', async () => {
    await expect(api.auth.login('auditor@demo', 'nope')).rejects.toMatchObject({ status: 401 })
  })
})
