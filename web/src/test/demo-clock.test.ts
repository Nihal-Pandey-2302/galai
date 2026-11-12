// The static demo's today is shown at a fixed demo clock: 15 min before the unit's scripted demand
// alert (else its first scripted fault), heats done by then tapped, the alert kept while it is ahead.
// Expectations are read from the committed demo file, so a regenerated demo keeps the test meaningful.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import { api } from '../views/supervisor/api'

const DEMO = join(__dirname, '../../public/demo')
const read = (p: string) => JSON.parse(readFileSync(join(DEMO, p), 'utf8'))
const slot = (hhmm: string) => Number(hhmm.slice(0, 2)) * 4 + Number(hhmm.slice(3, 5)) / 15

beforeAll(() => {
  vi.stubGlobal('fetch', async (url: string) => {
    const path = String(url).split('demo/')[1]
    try { return new Response(readFileSync(join(DEMO, path), 'utf8'), { status: 200 }) } catch { return new Response('', { status: 404 }) }
  })
})
afterAll(() => { vi.unstubAllGlobals() })

describe('static demo clock', () => {
  it('reads whole minutes when the cue is off the quarter hour', async () => {
    for (const key of ['kolhapur_small', 'rajkot_shared3', 'belagavi_changeover']) {
      const d = (await api.share(`demo-${key}`)).today!
      expect(d.plan.now).toMatch(/^\d\d:\d\d$/)
    }
  })

  it('pins today 15 min before the scripted cue and shows the day as of then', async () => {
    const file = read('units/kolhapur_medium.json')
    const cue: string = file.md_alerts[0]?.planned_start ?? file.replans[0].now
    const share = await api.share('demo-kolhapur_medium')
    const d = share.today!
    expect(d.demo_clock).toBe(true)
    let at = slot(cue)
    const w = d.plan.window
    if (at < w[0][0] && at + 96 <= w[w.length - 1][1]) at += 96
    const now = Math.max(w[0][0], at - 1)
    expect(d.plan.now_slot).toBe(now)
    const mins = Math.round(now * 15) % 1440
    expect(d.plan.now).toBe(`${String(Math.floor(mins / 60)).padStart(2, '0')}:${String(mins % 60).padStart(2, '0')}`)
    for (const h of d.plan.heats) {
      if (h.tap_slot <= now) expect(h.status).toBe('tapped')
      else if (h.first_slot <= now) expect(h.status).toBe('running')
      else expect(h.status).toBe('planned')
    }
    // the plan's figures are the file's, untouched
    expect(d.plan.numbers).toEqual(file.today.plan.numbers)
    // the alert is ahead of the clock, so it is shown
    if (file.md_alerts[0]) expect(d.plan.md_alert?.heat_id).toBe(file.md_alerts[0].heat_id)
    // tomorrow is not pinned
    expect(share.tomorrow?.demo_clock).toBeFalsy()
  })
})
