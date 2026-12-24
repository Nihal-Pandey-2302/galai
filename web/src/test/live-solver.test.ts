// The static demo's hosted live solver (row X1): a live answer carries the solver's own measured time and
// proof; a slow or unreachable solver gives the precomputed plan, labelled; a refused change says why.
// The live answers here were recorded from the solver's app (src/fixtures/live/): the deployed one, or the same
// code served locally until the next deploy (then only wall_s differs).
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, planLive } from '../views/supervisor/api'
import { LIVE_URL, LiveRefused, LiveUnavailable, solveLive } from '../views/supervisor/live'

const DEMO = join(__dirname, '../../public/demo')
const LIVE = join(__dirname, '../fixtures/live')
const file = (dir: string, p: string) => readFileSync(join(dir, p), 'utf8')
// the static demo's clock (api.ts demoCue, pinDemoClock): one slot before Kolhapur medium's first demand alert
const ALERT = JSON.parse(file(DEMO, 'units/kolhapur_medium.json')).md_alerts[0] as { furnace: string; planned_start: string }
const CLOCK_SLOT = Number(ALERT.planned_start.slice(0, 2)) * 4 + Number(ALERT.planned_start.slice(3)) / 15 - 1
const CLOCK = `${String(Math.floor(CLOCK_SLOT / 4)).padStart(2, '0')}:${String((CLOCK_SLOT % 4) * 15).padStart(2, '0')}`

type Answer = (path: string, body: Record<string, unknown>, init?: RequestInit) => Promise<Response>
function stub(answer: Answer) {
  const calls: { path: string; body: Record<string, unknown> }[] = []
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const u = String(url)
    if (u.includes('/demo/')) {
      try { return new Response(file(DEMO, u.split('demo/')[1]), { status: 200 }) } catch { return new Response('', { status: 404 }) }
    }
    const path = u.slice(LIVE_URL.length)
    const body = JSON.parse(String(init?.body ?? '{}'))
    calls.push({ path, body })
    return answer(path, body, init)
  })
  return calls
}
const never: Answer = (_p, _b, init) => new Promise((_res, rej) =>
  init?.signal?.addEventListener('abort', () => rej(new DOMException('aborted', 'AbortError'))))

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers() })

describe('hosted live solver', () => {
  it('is on in the static build, at the deployed address', () => {
    expect(LIVE_URL).toMatch(/^https:\/\/.+\.modal\.run$/)
  })

  it('plans tomorrow live: the answer is shown with its own measured time and proof', async () => {
    stub(async () => new Response(file(LIVE, 'kolhapur_medium.plan.json'), { status: 200 }))
    const share = await api.share('demo-kolhapur_medium')
    const d = await planLive(share, 'tomorrow')
    const rec = JSON.parse(file(LIVE, 'kolhapur_medium.plan.json'))
    expect(d.live).toMatchObject({ wall_ms: rec.live.wall_ms, proven_optimal: rec.live.proven_optimal })
    expect(d.live!.round_trip_ms).toBeGreaterThanOrEqual(0)
    expect(d.liveFallback).toBeFalsy()
    expect(d.plan.numbers.total_rs).toBe(rec.plan.numbers.total_rs)
  })

  it('says "waking" while a container starts, and falls back to the precomputed plan, labelled', async () => {
    stub(never)
    const share = await api.share('demo-kolhapur_medium')
    const onWaking = vi.fn()
    const d = await planLive(share, 'tomorrow', { onWaking, wakingMs: 10, fallbackMs: 60 })
    expect(onWaking).toHaveBeenCalledOnce()
    expect(d.liveFallback).toBe(true)
    expect(d.live).toBeUndefined()
    expect(d.plan).toEqual(share.tomorrow!.plan)
  })

  it('after a live answer, a late solver falls back to the precomputed plan, not the earlier live one', async () => {
    stub(async () => new Response(file(LIVE, 'kolhapur_medium.plan.json'), { status: 200 }))
    const share = await api.share('demo-kolhapur_medium')
    const first = await planLive(share, 'tomorrow')
    stub(never)
    const late = await planLive({ ...share, tomorrow: first }, 'tomorrow', { wakingMs: 10, fallbackMs: 60 })
    expect(late.liveFallback).toBe(true)
    expect(late.live).toBeUndefined()
    expect(late.id).toBe(share.tomorrow!.id)
  })

  it('falls back at once when the solver cannot be reached or is busy', async () => {
    stub(async () => { throw new TypeError('Failed to fetch') })
    await expect(solveLive('/plan', {})).rejects.toBeInstanceOf(LiveUnavailable)
    stub(async () => new Response('{"detail":"too many requests"}', { status: 429 }))
    await expect(solveLive('/plan', {})).rejects.toBeInstanceOf(LiveUnavailable)
  })

  it("a refused change is an error with the solver's reason, not a fallback", async () => {
    stub(async () => new Response('{"detail":"no plan: the furnace is down all day"}', { status: 409 }))
    const share = await api.share('demo-kolhapur_medium')
    await expect(api.replan(share.token, share.today!, '10:50', [{ kind: 'furnace_down', furnace: 'A' }]))
      .rejects.toThrow(LiveRefused)
  })

  it('re-plans a trip that starts later from the screen\'s clock, live: the change is a window, not the new now', async () => {
    const calls = stub(async () => new Response(file(LIVE, 'kolhapur_medium.replan.json'), { status: 200 }))
    const share = await api.share('demo-kolhapur_medium')
    expect(share.today!.plan.now).toBe(CLOCK)
    const r = await api.replan(share.token, share.today!, CLOCK,
                               [{ kind: 'furnace_down', furnace: 'B', from: '13:00', until: '14:00' }])
    expect(calls.at(-1)).toEqual({ path: '/replan', body: { unit: 'kolhapur_medium', now: CLOCK,
      changes: [{ kind: 'furnace_down', furnace: 'B', from: '13:00', until: '14:00' }] } })
    expect(r.precomputed).toBeFalsy()
    // the recorded answer: planned from the demo clock, so the alert's heat on B, due a slot later, is the
    // planner's to move, not done
    expect(r.plan.now).toBe(CLOCK)
    expect(r.plan.heats.filter((h) => h.status !== 'planned').every((h) => h.first_slot < CLOCK_SLOT)).toBe(true)
    expect(r.plan.heats.some((h) => h.furnace === ALERT.furnace && h.start === ALERT.planned_start && h.status !== 'planned')).toBe(false)
  })

  it('a change already under way is sent with the screen\'s clock too, so the server cuts the running heat', async () => {
    const calls = stub(async () => new Response(file(LIVE, 'kolhapur_medium.replan.json'), { status: 200 }))
    const share = await api.share('demo-kolhapur_medium')
    await api.replan(share.token, share.today!, '14:00', [{ kind: 'furnace_down', furnace: 'B', from: '13:45', until: '15:00' }])
    expect(calls.at(-1)).toEqual({ path: '/replan', body: { unit: 'kolhapur_medium', now: '14:00',
      changes: [{ kind: 'furnace_down', furnace: 'B', from: '13:45', until: '15:00' }] } })
  })

  it('a scripted fault falls back to its precomputed re-plan when the solver is late', async () => {
    stub(async () => { throw new TypeError('Failed to fetch') })
    const share = await api.share('demo-kolhapur_medium')
    const r = await api.replan(share.token, share.today!, share.today!.plan.now!, [{ kind: 'power_cut', from: '14:35', until: '15:05' }])
    expect(r.precomputed).toBe(true)
    expect(r.liveFallback).toBe(true)
    const other = await api.replan(share.token, share.today!, share.today!.plan.now!, [{ kind: 'extra_heats', n: 1 }])
    expect(other.needsLocal).toBe(true)
    expect(other.liveFallback).toBe(true)
  })
})
