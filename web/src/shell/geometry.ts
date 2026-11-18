// Placing a label on a bar (kit: RangeBar and MeterBar marks).

/** Where a mark's label starts, in px from the track's left edge: centred on the mark, but never past either
 *  end of the track. A label wider than the track starts at its left edge (the caller wraps it to the width). */
export function labelLeft(markX: number, labelW: number, trackW: number): number {
  if (labelW >= trackW) return 0
  return Math.min(Math.max(0, markX - labelW / 2), trackW - labelW)
}

export interface EndItem { x: number; w: number; optional?: boolean }
export interface EndPlace { left: number; row: number }

/** Rows for the labels under a range bar (kit: RangeBar). Each label sits under its own mark, centred and clamped
 *  to the track as `labelLeft` does; labels are placed in the order given, each on the first row where it keeps
 *  `gap` px from the others, so a value and its unit never wrap and never overlap. An optional label (the scale's
 *  zero) may use the first two rows only and is dropped (null) when it fits neither. */
export function placeEnds(items: EndItem[], trackW: number, gap = 8): (EndPlace | null)[] {
  const rows: { l: number; r: number }[][] = []
  return items.map((it) => {
    const w = Math.min(it.w, trackW)
    const left = labelLeft(it.x, w, trackW)
    const box = { l: left, r: left + w }
    const limit = it.optional ? 2 : rows.length + 1
    for (let row = 0; row < limit; row++) {
      rows[row] ??= []
      if (rows[row].every((b) => box.r + gap <= b.l || box.l >= b.r + gap)) {
        rows[row].push(box)
        return { left, row }
      }
    }
    return null
  })
}
