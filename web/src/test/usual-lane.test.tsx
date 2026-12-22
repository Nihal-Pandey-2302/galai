// The usual day under the plan's heats (the day chart's faint lane): drawn from plan.usual_heats as served,
// on a fixture made by planning.plan_day (fixtures/supervisor/make.py --usual-only), never from figures typed in.
import { render } from '@testing-library/react'
import { beforeAll, describe, expect, it } from 'vitest'
import usual from '../fixtures/supervisor/kolhapur_medium.usual.json'
import plain from '../fixtures/supervisor/kolhapur_medium.tomorrow.json'
import { I18nProvider, loadLang, type Lang } from '../shell/i18n'
import { Lanes, LanesLegend } from '../views/supervisor/Lanes'
import type { Plan, Tod } from '../views/supervisor/types'

beforeAll(() => {
  window.matchMedia = ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as never
})

async function draw(file: { plan: unknown; tod: unknown; unit: { furnaces: string[] } }, now: number | null = null, lang: Lang = 'en') {
  await loadLang(lang)
  const plan = file.plan as Plan
  return render(
    <I18nProvider lang={lang}>
      <Lanes plan={plan} tod={file.tod as Tod} furnaces={file.unit.furnaces} now={now} print />
      <LanesLegend usual={!!plan.usual_heats?.length} />
    </I18nProvider>,
  )
}

describe('the usual-day lane', () => {
  it('draws one faint bar per usual heat, on its own furnace, from its first busy slot to its tap', async () => {
    const { container } = await draw(usual)
    const plan = usual.plan as unknown as Plan
    const rows = plan.usual_heats!
    expect(rows.length).toBe(plan.heats.length)
    const lanes = container.querySelectorAll('.sv-usual')
    expect(lanes.length).toBe(usual.unit.furnaces.length)
    usual.unit.furnaces.forEach((f, i) => {
      const bars = [...lanes[i].querySelectorAll('rect')]
      const mine = rows.filter((h) => h.furnace === f)
      expect(bars.length).toBe(mine.length)
      // left to right in served order, each as wide as its first slot to its tap (13 px a slot in print)
      bars.forEach((r, k) => expect(Number(r.getAttribute('width'))).toBeCloseTo((mine[k].tap_slot - mine[k].first_slot) * 13))
      expect(bars.map((r) => r.querySelector('title')!.textContent)).toEqual(
        mine.map((h) => `The usual day: ${h.cold ? h.first : h.start} to tap ${h.tap}`))
    })
    // a picture only: the heats a reader can open are still the plan's own
    expect(lanes[0].getAttribute('aria-hidden')).toBe('true')
    expect(container.querySelectorAll('g.sv-heat').length).toBe(plan.heats.length)
    expect(container.querySelector('.sv-legend')!.textContent).toContain('The usual day, same heats')
  })

  it('is left out, with its legend entry, when the plan has no usual day (a re-plan, an older file)', async () => {
    const { container } = await draw(plain)
    expect(container.querySelector('.sv-usual')).toBeNull()
    expect(container.querySelector('.sv-legend')!.textContent).not.toContain('usual')
  })

  it('names the lane in Hindi and Marathi', async () => {
    for (const [lang, word] of [['hi', 'सामान्य दिन, वही हीट'], ['mr', 'नेहमीचा दिवस, त्याच हीट']] as const) {
      const { container, unmount } = await draw(usual, null, lang)
      expect(container.querySelector('.sv-legend')!.textContent).toContain(word)
      unmount()
    }
  })

  it('outlines the next heat to start once the day has a now', async () => {
    const plan = usual.plan as unknown as Plan
    const now = 36                                   // 09:00
    const next = plan.heats.filter((h) => h.start_slot >= now).sort((p, q) => p.start_slot - q.start_slot)[0]
    const { container } = await draw(usual, now)
    const outlined = [...container.querySelectorAll('g.sv-heat.next')]
    expect(outlined.length).toBe(1)
    expect(outlined[0].getAttribute('aria-label')).toContain(next.id)
    const { container: none } = await draw(usual)
    expect(none.querySelector('g.sv-heat.next')).toBeNull()
  })
})
