// The tour's step machine (W6). The step index lives in sessionStorage, so a tour survives a reload and ends
// with the tab. The moves are pure (start, next, back, end) and say where to go; `apply` stores the step and
// navigates. An external step (the documents on GitHub) stays on the current screen.
import { navigate } from '../../shell/router'
import { tourSteps, type Step } from './steps'

export const KEY = 'galai.tour.step'
/** Fired on window whenever the stored step changes, so the bar can follow. */
export const EVENT = 'galai:tour'

/** Where a move leaves the tour: the step to store (null: no tour) and the route to open (null: stay). */
export interface Move { step: number | null; go: string | null }

const at = (steps: Step[], i: number): Move => ({ step: i, go: steps[i].external ? null : steps[i].href.replace(/^#/, '') })

export const start = (steps: Step[]): Move => at(steps, 0)
/** The last step's next is "Finish": the tour ends and Home opens. */
export const next = (steps: Step[], i: number): Move => (i + 1 >= steps.length ? { step: null, go: '/' } : at(steps, i + 1))
export const back = (steps: Step[], i: number): Move => at(steps, Math.max(0, i - 1))
export const end = (): Move => ({ step: null, go: null })

/** The stored step, if a tour is on and the index is one of this build's steps. */
export function readStep(n = tourSteps().length): number | null {
  try {
    const v = sessionStorage.getItem(KEY)
    if (v == null) return null
    const i = Number(v)
    return Number.isInteger(i) && i >= 0 && i < n ? i : null
  } catch { return null }
}

export function apply(m: Move) {
  try {
    if (m.step == null) sessionStorage.removeItem(KEY)
    else sessionStorage.setItem(KEY, String(m.step))
  } catch { /* storage blocked: the bar follows the event for this page only */ }
  window.dispatchEvent(new CustomEvent(EVENT, { detail: m.step }))
  if (m.go != null) navigate(m.go)
}

/** "Take the tour": step 1 and its screen. */
export function startTour() { apply(start(tourSteps())) }
