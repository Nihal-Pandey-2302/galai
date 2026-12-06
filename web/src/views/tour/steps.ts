// The guided tour's eight steps (s18), shared by the list on Home (TourPanel) and the bar that walks
// them (W6, TourBar). The demo's own units and screens; '?as=auditor' opens a signed-in screen without the
// sign-in page. `anchor` is a card on that screen the step is about: the bar scrolls to it and opens it.
import { ROUTES } from '../../shell/router'

import { DOCS, REPO } from '../../shell/demo'

export { DOCS, REPO }

export type Step = { key: string; href: string; external?: boolean; needs?: string; anchor?: string }

export const STEPS: Step[] = [
  { key: 'bill', href: '#/demo/bill' },
  { key: 'plan', href: '#/s/demo-kolhapur_medium/tomorrow' },
  { key: 'alert', href: '#/s/demo-kolhapur_medium/live?at=alert' },
  { key: 'heats', href: '#/u/kolhapur_medium/workbench?as=auditor', anchor: 'heats' },
  { key: 'solar', href: '#/s/demo-kolhapur_medium', anchor: 'sv-solar' },
  { key: 'pilot', href: '#/pilot', needs: '/pilot' },
  { key: 'mv', href: '#/u/kolhapur_medium/mv?as=auditor', needs: '/u/:unit/mv' },
  { key: 'docs', href: `${DOCS}/METHODOLOGY.md`, external: true },
]

/** The steps this build has screens for. */
export const tourSteps = (): Step[] => STEPS.filter((s) => !s.needs || ROUTES.some((r) => r.path === s.needs))
