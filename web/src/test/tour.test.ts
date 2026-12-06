// The tour bar's step machine (W6): start, next, back, end, and a reload (the step is read back from
// sessionStorage). The documents step is external: the bar stays on the screen it is on.
import { afterEach, describe, expect, it } from 'vitest'
import { apply, back, end, KEY, next, readStep, start, startTour } from '../views/tour/state'
import { tourSteps } from '../views/tour/steps'

const steps = tourSteps()
afterEach(() => { sessionStorage.clear(); location.hash = '' })

describe('tour steps', () => {
  it('has the eight steps, the workbench one pointing at the measured heats card', () => {
    expect(steps.map((s) => s.key)).toEqual(['bill', 'plan', 'alert', 'heats', 'solar', 'pilot', 'mv', 'docs'])
    expect(steps.find((s) => s.key === 'heats')?.anchor).toBe('heats')
  })
})

describe('tour moves', () => {
  it('starts at step 1 on its screen', () => {
    expect(start(steps)).toEqual({ step: 0, go: '/demo/bill' })
  })
  it('goes next and back through the screens, keeping the query', () => {
    expect(next(steps, 0)).toEqual({ step: 1, go: '/s/demo-kolhapur_medium/tomorrow' })
    expect(next(steps, 2)).toEqual({ step: 3, go: '/u/kolhapur_medium/workbench?as=auditor' })
    expect(back(steps, 3)).toEqual({ step: 2, go: '/s/demo-kolhapur_medium/live?at=alert' })
    expect(back(steps, 0)).toEqual({ step: 0, go: '/demo/bill' })
  })
  it('stays on the current screen for the external step, and finishes on Home', () => {
    expect(next(steps, steps.length - 2)).toEqual({ step: steps.length - 1, go: null })
    expect(next(steps, steps.length - 1)).toEqual({ step: null, go: '/' })
  })
  it('ends where it is', () => {
    expect(end()).toEqual({ step: null, go: null })
  })
})

describe('tour state', () => {
  it('keeps the step through a reload and drops it at the end', () => {
    startTour()
    expect(sessionStorage.getItem(KEY)).toBe('0')
    expect(location.hash).toBe('#/demo/bill')
    apply(next(steps, 0))
    expect(readStep()).toBe(1)          // what a reload reads
    apply(end())
    expect(readStep()).toBeNull()
    expect(location.hash).toBe('#/s/demo-kolhapur_medium/tomorrow')   // End stays on the screen
  })
  it('ignores a stored step this build does not have', () => {
    sessionStorage.setItem(KEY, '99')
    expect(readStep()).toBeNull()
    sessionStorage.setItem(KEY, 'x')
    expect(readStep()).toBeNull()
  })
  it('tells the bar when the step changes', () => {
    const seen: unknown[] = []
    const on = (e: Event) => seen.push((e as CustomEvent).detail)
    window.addEventListener('galai:tour', on)
    startTour(); apply(end())
    window.removeEventListener('galai:tour', on)
    expect(seen).toEqual([0, null])
  })
})
