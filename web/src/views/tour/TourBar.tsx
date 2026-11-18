// The tour bar's slot (W6): App renders <TourBar /> under the demo strip. Static demo only. Nothing loads
// until a tour is on; then the tour strings and the bar itself load, as the tour list does on Home.
import { lazy, Suspense, useEffect, useState } from 'react'
import { useArea } from '../../shell/i18n'
import { useSession } from '../../shell/session'
import { EVENT, readStep } from './state'

const Bar = lazy(() => import('./TourBarView'))

export function TourBar() {
  const { api } = useSession()
  return api.mode === 'mock' ? <Follow /> : null
}

function Follow() {
  const [step, setStep] = useState<number | null>(() => readStep())
  useEffect(() => {
    // storage can be blocked (a private window): then the event's own step keeps the bar for this page
    const on = (e: Event) => setStep(readStep() ?? ((e as CustomEvent).detail ?? null))
    window.addEventListener(EVENT, on)
    return () => window.removeEventListener(EVENT, on)
  }, [])
  return step == null ? null : <Load step={step} />
}

function Load({ step }: { step: number }) {
  const ready = useArea('tour')
  return ready ? <Suspense fallback={null}><Bar key={step} step={step} /></Suspense> : null
}
