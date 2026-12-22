// The front door's picture (demo only): the demo unit's precomputed plan for tomorrow, drawn by the supervisor's
// own lanes, and its saving against the usual day as the plan file serves it (vs_usual.saving_rs). Loaded
// on its own, so the first download stays the same size; nothing here is computed, only placed.
import { useEffect, useState } from 'react'
import { api, mockToken } from '../supervisor/api'
import { fitGeom, hasNormal, Lanes, LanesLegend, span, useWidth } from '../supervisor/Lanes'
import type { DayPlan } from '../supervisor/types'
import { useI18n } from '../../shell'
import '../supervisor/supervisor.css'

export default function HomePlan({ unit, name }: { unit: string; name: string }) {
  const { t, fmt } = useI18n()
  const [day, setDay] = useState<DayPlan | null>(null)
  const [box, width] = useWidth<HTMLDivElement>()
  useEffect(() => {
    let live = true
    api.share(mockToken(unit)).then((s) => { if (live) setDay(s.tomorrow) }, () => { /* the card stays without its picture */ })
    return () => { live = false }
  }, [unit])
  const plan = day?.plan
  const [a, b] = plan ? span(plan) : [0, 0]
  const saving = plan?.vs_usual?.saving_rs
  return (
    <section className="k-card hm-plan" aria-labelledby="hm-plan-title">
      <div className="hm-plan-head">
        <h2 className="k-h2" id="hm-plan-title">{t('home.planCard.title', { unit: name })}</h2>
        <span className="k-chip k-chip-prov k-prov-synthetic">{t('home.planCard.label')}</span>
      </div>
      <div ref={box} className="hm-plan-chart">
        {day && plan && width > 0 && (
          <Lanes plan={plan} tod={day.tod} furnaces={day.unit.furnaces} geom={fitGeom(a, b, width, false)} />
        )}
      </div>
      {day && plan && (
        <>
          <LanesLegend solar={!!plan.numbers.pv} normal={hasNormal(day.tod, a, b)} usual={!!plan.usual_heats?.length} />
          {saving != null && saving > 0 && (
            <p className="hm-plan-saving"><b>{t('home.planCard.saving', { v: fmt.rs(saving) })}</b> <span>{t('home.planCard.same')}</span></p>
          )}
        </>
      )}
    </section>
  )
}
