// Where the kVA charts put their text labels (layout only: no figure is computed here). Widths are the
// labels' measured widths in px (an estimate until the browser has drawn them once).

export type Side = 'start' | 'end'
export type MarkPlace = { x: number; anchor: Side; row: number; x0: number; x1: number }

const PAD = 3        // between a mark's line and its label
const GAP = 6        // between two labels on one row

const box = (x: number, w: number, side: Side): [number, number] => (side === 'start' ? [x + PAD, x + PAD + w] : [x - PAD - w, x - PAD])

/** Labels for marks on vertical lines (the meter's alert and trip), on rows above the plot: each label beside
 *  its own line, right of it when it fits, else left. Labels on one row never overlap; when no choice of sides
 *  keeps every label on the first row apart, a later label goes up a row. `xs` in any order; the result is in
 *  the same order. */
export function placeMarks(xs: number[], widths: number[], left: number, right: number): MarkPlace[] {
  const n = xs.length
  const order = xs.map((_, i) => i).sort((p, q) => xs[p] - xs[q])
  const inside = ([a, b]: [number, number]) => a >= left && b <= right
  const apart = (p: [number, number], q: [number, number]) => p[1] + GAP <= q[0] || q[1] + GAP <= p[0]
  // one row: try every choice of sides (n is small: two or three marks), left to right, labels right first
  if (n <= 6) {
    for (let mask = 0; mask < 1 << n; mask++) {
      const boxes: [number, number][] = []
      const sides: Side[] = []
      let ok = true
      for (let k = 0; k < n && ok; k++) {
        const i = order[k]
        const side: Side = mask & (1 << k) ? 'end' : 'start'
        const b = box(xs[i], widths[i], side)
        ok = inside(b) && boxes.every((o) => apart(o, b))
        boxes.push(b); sides.push(side)
      }
      if (ok) {
        const out: MarkPlace[] = new Array(n)
        order.forEach((i, k) => { out[i] = { x: xs[i], anchor: sides[k], row: 0, x0: boxes[k][0], x1: boxes[k][1] } })
        return out
      }
    }
  }
  // rows, left to right: the lowest row and side where the label fits and meets no other
  const rows: [number, number][][] = []
  const out: MarkPlace[] = new Array(n)
  for (const i of order) {
    let placed: MarkPlace | null = null
    for (let row = 0; !placed; row++) {
      rows[row] ??= []
      for (const side of ['start', 'end'] as Side[]) {
        const b = box(xs[i], widths[i], side)
        if (inside(b) && rows[row].every((o) => apart(o, b))) { placed = { x: xs[i], anchor: side, row, x0: b[0], x1: b[1] }; break }
      }
      // wider than the chart on both sides: on a row of its own, to the right
      if (!placed && row >= n) placed = { x: xs[i], anchor: 'start', row, x0: xs[i] + PAD, x1: xs[i] + PAD + widths[i] }
    }
    rows[placed.row].push([placed.x0, placed.x1])
    out[i] = placed
  }
  return out
}

/** A limit line's label (contract demand less margin, billed): right-aligned, at the right of the plot when it
 *  crosses no vertical line there, else at the right end of the widest-placed gap between lines where it fits.
 *  `texts` in order of preference with their widths. Returns the chosen text and its right edge; with no room
 *  anywhere, the first text at the plot's right (as before). */
export function placeLimit(texts: { text: string; w: number }[], obstacles: number[], left: number, right: number) {
  const xs = [...obstacles].filter((x) => x > left && x < right).sort((p, q) => p - q)
  const gaps: [number, number][] = []
  let from = left
  for (const x of xs) { gaps.push([from, x - 4]); from = x + 4 }
  gaps.push([from, right])
  for (const t of texts) {
    for (let g = gaps.length - 1; g >= 0; g--) {
      const [a, b] = gaps[g]
      if (b - a >= t.w) return { text: t.text, end: b }
    }
  }
  return { text: texts[0].text, end: right }
}
