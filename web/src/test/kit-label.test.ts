// A bar's mark label never leaves the bar's box (kit: RangeBar, MeterBar), whatever the position or the
// language: a long Marathi label on a 330 px track at 5%, 50%, 81% and 97%, and one wider than the track.
import { describe, expect, it } from 'vitest'
import { labelLeft } from '../shell/geometry'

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
