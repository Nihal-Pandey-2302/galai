// The kVA charts' labels: a mark's label beside its own line and never on another mark's label; a limit's
// label clear of the marks' lines where a gap is wide enough.
import { describe, expect, it } from 'vitest'
import { placeLimit, placeMarks } from '../views/supervisor/chartLabels'

const overlap = (p: { x0: number; x1: number; row: number }, q: { x0: number; x1: number; row: number }) =>
  p.row === q.row && p.x0 < q.x1 && q.x0 < p.x1

describe('placeMarks', () => {
  it('keeps each label beside its line, right of it when there is room', () => {
    const [a] = placeMarks([100], [60], 40, 400)
    expect(a).toMatchObject({ anchor: 'start', row: 0 })
    expect(a.x0).toBeGreaterThan(100)
  })

  it('puts a label left of its line at the right edge', () => {
    const [a] = placeMarks([380], [60], 40, 400)
    expect(a.anchor).toBe('end')
    expect(a.x1).toBeLessThan(380)
  })

  it('never lets two labels meet, for any pair of times on a phone-wide chart', () => {
    for (let p = 40; p <= 400; p += 7) {
      for (let q = p; q <= 400; q += 11) {
        const [a, b] = placeMarks([p, q], [72, 66], 40, 400)
        expect(overlap(a, b), `marks at ${p} and ${q}`).toBe(false)
        for (const m of [a, b]) {
          expect(m.x0).toBeGreaterThanOrEqual(40)
          expect(m.x1).toBeLessThanOrEqual(400)
        }
      }
    }
  })

  it('splits two close marks to either side of their lines before it adds a row', () => {
    const [a, b] = placeMarks([200, 230], [70, 60], 40, 400)
    expect([a.row, b.row]).toEqual([0, 0])
    expect([a.anchor, b.anchor]).toEqual(['end', 'start'])
  })

  it('takes a second row when neither side keeps them apart (two marks at the left edge)', () => {
    const [a, b] = placeMarks([60, 62], [70, 60], 40, 400)
    expect(overlap(a, b)).toBe(false)
    expect(Math.max(a.row, b.row)).toBe(1)
  })
})

describe('placeLimit', () => {
  const texts = [{ text: 'full', w: 120 }, { text: 'short', w: 60 }]

  it('sits at the right of the plot when no line crosses it', () => {
    expect(placeLimit(texts, [100], 40, 400)).toEqual({ text: 'full', end: 400 })
  })

  it('ends left of a line that would cross it, or right of it, where it fits', () => {
    const r = placeLimit(texts, [350], 40, 400)
    expect(r.text).toBe('full')
    expect(r.end).toBeLessThanOrEqual(346)
  })

  it('takes the short wording when only that fits a gap', () => {
    const r = placeLimit(texts, [120, 200, 300], 40, 400)
    expect(r).toEqual({ text: 'short', end: 400 })
  })

  it('keeps the first wording at the right when no gap is wide enough', () => {
    expect(placeLimit(texts, [80, 130, 180, 230, 280, 330, 380], 40, 400)).toEqual({ text: 'full', end: 400 })
  })
})
