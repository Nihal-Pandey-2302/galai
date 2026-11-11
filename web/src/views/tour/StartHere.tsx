// "Start here" (s18): the static demo's guided tour. This wrapper is all the first download carries;
// the panel and its strings load only in the demo (never on the live system).
import { lazy, Suspense } from 'react'
import { useArea } from '../../shell/i18n'
import { useSession } from '../../shell/session'

const TourPanel = lazy(() => import('./TourPanel'))

export function StartHere() {
  const { api } = useSession()
  return api.mode === 'mock' ? <DemoTour /> : null
}

function DemoTour() {
  const ready = useArea('tour')
  return ready ? <Suspense fallback={null}><TourPanel /></Suspense> : null
}
