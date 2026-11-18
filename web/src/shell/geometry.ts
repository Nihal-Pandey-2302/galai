// Placing a label on a bar (kit: RangeBar and MeterBar marks).

/** Where a mark's label starts, in px from the track's left edge: centred on the mark, but never past either
 *  end of the track. A label wider than the track starts at its left edge (the caller wraps it to the width). */
export function labelLeft(markX: number, labelW: number, trackW: number): number {
  if (labelW >= trackW) return 0
  return Math.min(Math.max(0, markX - labelW / 2), trackW - labelW)
}
