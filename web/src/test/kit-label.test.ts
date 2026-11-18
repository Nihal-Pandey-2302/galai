// A bar's mark label never leaves the bar's box (kit: RangeBar, MeterBar), whatever the position or the
// language: a long Marathi label on a 330 px track at 5%, 50%, 81% and 97%, and one wider than the track.
import { describe, expect, it } from 'vitest'
import { labelLeft, placeEnds } from '../shell/geometry'

describe('mark label placement', () => {
  const track = 330                                   // a 360 px phone less the card's padding
  const label = 250                                    // "सिम्युलेशनमधील खरा आकडा: Rs 39,21,800" at 13 px, about
  for (const pct of [5, 50, 81, 97]) {
    it(`stays inside the track at ${pct}%`, () => {
      const left = labelLeft((pct / 100) * track, label, track)
      expect(left).toBeGreaterThanOrEqual(0)
      expect(left + label).toBeLessThanOrEqual(track)
    })
  }
  it('is centred on the mark where there is room', () => {
    expect(labelLeft(165, 100, 330)).toBe(115)
  })
  it('starts at the left edge when wider than the track (it then wraps to the width)', () => {
    expect(labelLeft(200, 400, 330)).toBe(0)
  })
})

describe('range bar labels', () => {
  it('puts each label under its own mark when they fit in one row', () => {
    const [lo, hi, v] = placeEnds([{ x: 200, w: 80 }, { x: 330, w: 80 }, { x: 260, w: 30 }], 330)
    expect(lo).toEqual({ left: 160, row: 0 })
    expect(hi).toEqual({ left: 250, row: 0 })              // clamped at the right end
    expect(v).toEqual({ left: 245, row: 1 })                // it would touch both ends, so it takes the next row
  })
  it('moves a label to a further row instead of wrapping or overlapping (a 120 px tile)', () => {
    const [lo, hi] = placeEnds([{ x: 30, w: 66 }, { x: 120, w: 74 }], 120)
    expect(lo!.row).toBe(0)
    expect(hi!.row).toBe(1)
    for (const s of [lo!, hi!]) expect(s.left).toBeGreaterThanOrEqual(0)
    expect(hi!.left + 74).toBeLessThanOrEqual(120)
  })
  it('drops the optional zero only when it fits neither of the first two rows', () => {
    expect(placeEnds([{ x: 250, w: 60 }, { x: 330, w: 60 }, { x: 0, w: 40, optional: true }], 330)[2]).toEqual({ left: 0, row: 0 })
    expect(placeEnds([{ x: 10, w: 60 }, { x: 15, w: 60 }, { x: 0, w: 40, optional: true }], 330)[2]).toBeNull()
  })
})
