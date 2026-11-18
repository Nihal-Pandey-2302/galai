import type { ReactNode } from 'react'
import { RangeBar } from '../../shell'
import './cluster.css'

/** One cluster figure as its range: the label, and a bar from the low to the high end on a scale that starts at
 *  zero (or at the low end when it is below zero). Both ends are printed under the bar; `aria` reads them aloud.
 *  Nothing is worked out here: the ends come from the data, the bar only scales them. */
export function RangeTile({ label, low, high, fmt, aria, chip }: {
  label: ReactNode; low: number; high: number; fmt: (v: number) => ReactNode; aria: string; chip?: ReactNode
}) {
  return (
    <div className="k-tile cl-tile">
      <div className="k-tile-label">{label}{chip && <> {chip}</>}</div>
      <RangeBar low={low} high={high} min={Math.min(0, low)} max={Math.max(0, high)} fmt={fmt} label={aria} />
    </div>
  )
}
