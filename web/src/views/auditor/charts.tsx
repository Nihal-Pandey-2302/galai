// Small SVG charts for row 9. Palette: --galai (what Galai changes) and --base (the
// baseline), validated light and dark (dataviz validate_palette: CVD ΔE 21+, contrast >= 3:1).
import { useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import './row9.css'

/** Draw in CSS pixels (viewBox = container width), so text stays at its real size at any width. */
function useWidth(min = 300): [RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(640)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const ro = new ResizeObserver(([e]) => setW(Math.max(min, Math.round(e.contentRect.width))))
    ro.observe(el)
    return () => ro.disconnect()
  }, [min])
  return [ref, w]
}

/** Horizontal p5-p95 range with the p25-p75 box and the median dot, one row per policy or unit. */
export function RangeRows({ rows, fmt, zeroLabel }: {
  rows: { label: string; dist: { p5: number; p25: number; p50: number; p75: number; p95: number; mean: number }; note?: string }[]
  fmt: (v: number) => string
  zeroLabel: string
}) {
  const [ref, W] = useWidth()
  const ticks = niceTicks(Math.min(0, ...rows.map((r) => r.dist.p5)), Math.max(0, ...rows.map((r) => r.dist.p95)), 5)
  const lo = ticks[0], hi = ticks[ticks.length - 1]
  const L = Math.min(220, W * 0.38), R = 24, rowH = 40
  const x = (v: number) => L + ((v - lo) / (hi - lo || 1)) * (W - L - R)
  const H = rows.length * rowH + 28
  return (
    <div ref={ref}>
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="r9-chart" role="img" aria-label={rows.map((r) => r.label).join(', ')}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={x(t)} x2={x(t)} y1={4} y2={H - 22} className="r9-grid" />
          <text x={x(t)} y={H - 6} className="r9-tick" textAnchor="middle">{fmt(t)}</text>
        </g>
      ))}
      <line x1={x(0)} x2={x(0)} y1={4} y2={H - 22} className="r9-zero"><title>{zeroLabel}</title></line>
      {rows.map((r, i) => {
        const y = 14 + i * rowH
        return (
          <g key={r.label} className="r9-hit">
            <title>{`${r.label}: p5 ${fmt(r.dist.p5)} · p25 ${fmt(r.dist.p25)} · median ${fmt(r.dist.p50)} · p75 ${fmt(r.dist.p75)} · p95 ${fmt(r.dist.p95)} · mean ${fmt(r.dist.mean)}`}</title>
            <rect x={0} y={y - 6} width={W} height={rowH - 8} fill="transparent" />
            <foreignObject x={0} y={y - 8} width={L - 10} height={rowH - 6}><div className="r9-rowlabel">{r.label}</div></foreignObject>
            <line x1={x(r.dist.p5)} x2={x(r.dist.p95)} y1={y + 5} y2={y + 5} className="r9-whisker" />
            <rect x={x(r.dist.p25)} y={y} width={Math.max(2, x(r.dist.p75) - x(r.dist.p25))} height={10} rx={4} className="r9-box" />
            <circle cx={x(r.dist.p50)} cy={y + 5} r={5} className="r9-dot" />
          </g>
        )
      })}
    </svg>
    </div>
  )
}

/** A point estimate and its interval, one row each, against a zero line (the pilot's 95% intervals). */
export function IntervalRows({ rows, fmt, zeroLabel, label }: {
  rows: { label: string; mid: number; lo: number; hi: number; title: string }[]
  fmt: (v: number) => string
  zeroLabel: string
  /** what the chart shows; its accessible name is this and each row's title */
  label: string
}) {
  const [ref, W] = useWidth()
  const ticks = niceTicks(Math.min(0, ...rows.map((r) => r.lo)), Math.max(0, ...rows.map((r) => r.hi)), 5)
  const lo = ticks[0], hi = ticks[ticks.length - 1]
  const L = Math.min(220, W * 0.38), R = 24, rowH = 40
  const x = (v: number) => L + ((v - lo) / (hi - lo || 1)) * (W - L - R)
  const H = rows.length * rowH + 28
  return (
    <div ref={ref}>
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="r9-chart" role="img"
      aria-label={[label, ...rows.map((r) => r.title)].join('. ')}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={x(t)} x2={x(t)} y1={4} y2={H - 22} className="r9-grid" />
          <text x={x(t)} y={H - 6} className="r9-tick" textAnchor="middle">{fmt(t)}</text>
        </g>
      ))}
      <line x1={x(0)} x2={x(0)} y1={4} y2={H - 22} className="r9-zero"><title>{zeroLabel}</title></line>
      {rows.map((r, i) => {
        const y = 14 + i * rowH
        return (
          <g key={r.label} className="r9-hit">
            <title>{r.title}</title>
            <rect x={0} y={y - 6} width={W} height={rowH - 8} fill="transparent" />
            <foreignObject x={0} y={y - 8} width={L - 10} height={rowH - 6}><div className="r9-rowlabel">{r.label}</div></foreignObject>
            <line x1={x(r.lo)} x2={x(r.hi)} y1={y + 5} y2={y + 5} className="r9-whisker" />
            <circle cx={x(r.mid)} cy={y + 5} r={5} className="r9-dot" />
          </g>
        )
      })}
    </svg>
    </div>
  )
}

/** Two series per category (baseline vs Galai), columns from one baseline. */
export function PairBars({ cats, series, fmt }: {
  cats: { key: string; label: string; sub?: string }[]
  series: { key: 'base' | 'galai'; label: string; values: Record<string, number> }[]
  fmt: (v: number) => string
}) {
  const [ref, W] = useWidth()
  // sub-labels (zone hours) may list several windows: one window per line
  const subLines = (sub?: string) => (sub ? sub.split(', ') : [])
  const maxLines = Math.max(0, ...cats.map((c) => subLines(c.sub).length))
  const T = 14, B = 30 + 13 * maxLines, H = 176 + B
  const max = Math.max(1, ...series.flatMap((s) => cats.map((c) => s.values[c.key] ?? 0)))
  const ticks = niceTicks(0, max, 4)
  const top = ticks[ticks.length - 1]
  const y = (v: number) => H - B - (v / top) * (H - B - T)
  const slot = (W - 56) / cats.length
  const bw = Math.min(24, slot / 3)
  return (
    <figure className="r9-fig" ref={ref}>
      <Legend items={series.map((s) => ({ key: s.key, label: s.label }))} />
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="r9-chart" role="img" aria-label={series.map((s) => s.label).join(', ')}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={48} x2={W} y1={y(t)} y2={y(t)} className="r9-grid" />
            <text x={42} y={y(t) + 4} className="r9-tick" textAnchor="end">{fmt(t)}</text>
          </g>
        ))}
        {cats.map((c, i) => {
          const cx = 56 + slot * i + slot / 2
          return (
            <g key={c.key}>
              {series.map((s, j) => {
                const v = s.values[c.key] ?? 0
                const bx = cx + (j === 0 ? -bw - 1 : 1)
                return (
                  <g key={s.key} className="r9-hit">
                    <title>{`${c.label} · ${s.label}: ${fmt(v)}`}</title>
                    <path d={colPath(bx, y(v), bw, y(0))} className={`r9-col r9-${s.key}`} />
                  </g>
                )
              })}
              <text x={cx} y={H - B + 18} className="r9-label" textAnchor="middle">{c.label}</text>
              {subLines(c.sub).map((line, j) => (
                <text key={j} x={cx} y={H - B + 32 + 13 * j} className="r9-tick" textAnchor="middle">{line}</text>
              ))}
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

/** One series against a numeric x, with a crosshair tooltip. */
export function SweepLine({ points, xLabel, yLabel, fmtX, fmtY, marker }: {
  points: { x: number; y: number; tip?: string }[]
  xLabel: string
  yLabel: string
  fmtX: (v: number) => string
  fmtY: (v: number) => string
  marker?: number
}) {
  const [hover, setHover] = useState<number | null>(null)
  const [ref, W] = useWidth()
  const H = 252, L = 52, B = 40, T = 30, R = 16
  const xs = points.map((p) => p.x)
  const x0 = Math.min(...xs), x1 = Math.max(...xs)
  const ymax = Math.max(0.5, ...points.map((p) => p.y))
  const yticks = niceTicks(Math.min(0, ...points.map((p) => p.y)), ymax, 4)
  const ylo = yticks[0], yhi = yticks[yticks.length - 1]
  const x = (v: number) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R)
  const y = (v: number) => H - B - ((v - ylo) / (yhi - ylo || 1)) * (H - B - T)
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${x(p.x)},${y(p.y)}`).join(' ')
  const near = (cx: number) => points.reduce((b, p, i) => (Math.abs(x(p.x) - cx) < Math.abs(x(points[b].x) - cx) ? i : b), 0)
  const h = hover == null ? null : points[hover]
  return (
    <figure className="r9-fig" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="r9-chart" role="img" aria-label={`${yLabel}, ${xLabel}`}
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect()
          setHover(near(((e.clientX - r.left) / r.width) * W))
        }}
        onMouseLeave={() => setHover(null)}>
        {yticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className={t === 0 ? 'r9-zero' : 'r9-grid'} />
            <text x={L - 6} y={y(t) + 4} className="r9-tick" textAnchor="end">{fmtY(t)}</text>
          </g>
        ))}
        {points.map((p) => <text key={p.x} x={x(p.x)} y={H - B + 16} className="r9-tick" textAnchor="middle">{fmtX(p.x)}</text>)}
        <text x={(L + W - R) / 2} y={H - 4} className="r9-tick" textAnchor="middle">{xLabel}</text>
        <text x={L - 6} y={12} className="r9-tick" textAnchor="start">{yLabel}</text>
        {marker != null && <line x1={x(marker)} x2={x(marker)} y1={T} y2={H - B} className="r9-marker" />}
        <path d={d} className="r9-line" />
        {points.map((p) => <circle key={p.x} cx={x(p.x)} cy={y(p.y)} r={4} className="r9-dot" />)}
        {h && (
          <g pointerEvents="none">
            <line x1={x(h.x)} x2={x(h.x)} y1={T} y2={H - B} className="r9-cross" />
            <circle cx={x(h.x)} cy={y(h.y)} r={6} className="r9-dot" />
          </g>
        )}
      </svg>
      <div className="r9-tip" aria-live="polite">{h ? h.tip ?? `${fmtX(h.x)} · ${fmtY(h.y)}` : ' '}</div>
    </figure>
  )
}

/** A cost curve: one dot per option, filled where it is allowed and hollow where it is not, a line through
 *  them, ticked axes (the y axis need not start at zero; say so beside the chart), and a dashed marker. */
export function CostCurve({ points, xLabel, yLabel, fmtX, fmtY, marker, label }: {
  points: { x: number; y: number; ok: boolean; tip: string }[]
  xLabel: string
  yLabel: string
  fmtX: (v: number) => string
  fmtY: (v: number) => string
  marker?: number
  label: string
}) {
  const [hover, setHover] = useState<number | null>(null)
  const [ref, W] = useWidth()
  const H = 240, L = 60, B = 40, T = 26, R = 16
  const xticks = niceTicks(Math.min(...points.map((p) => p.x)), Math.max(...points.map((p) => p.x)), W < 480 ? 3 : 6)
  const yticks = niceTicks(Math.min(...points.map((p) => p.y)), Math.max(...points.map((p) => p.y)), 4)
  const x0 = xticks[0], x1 = xticks[xticks.length - 1], ylo = yticks[0], yhi = yticks[yticks.length - 1]
  const x = (v: number) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R)
  const y = (v: number) => H - B - ((v - ylo) / (yhi - ylo || 1)) * (H - B - T)
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${x(p.x)},${y(p.y)}`).join(' ')
  const near = (cx: number) => points.reduce((b, p, i) => (Math.abs(x(p.x) - cx) < Math.abs(x(points[b].x) - cx) ? i : b), 0)
  const h = hover == null ? null : points[hover]
  return (
    <figure className="r9-fig" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="r9-chart" role="img" aria-label={label}
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect()
          setHover(near(((e.clientX - r.left) / r.width) * W))
        }}
        onMouseLeave={() => setHover(null)}>
        {yticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="r9-grid" />
            <text x={L - 6} y={y(t) + 4} className="r9-tick" textAnchor="end">{fmtY(t)}</text>
          </g>
        ))}
        {xticks.map((t) => <text key={t} x={x(t)} y={H - B + 16} className="r9-tick" textAnchor="middle">{fmtX(t)}</text>)}
        <text x={(L + W - R) / 2} y={H - 4} className="r9-tick" textAnchor="middle">{xLabel}</text>
        <text x={4} y={12} className="r9-tick" textAnchor="start">{yLabel}</text>
        {marker != null && <line x1={x(marker)} x2={x(marker)} y1={T} y2={H - B} className="r9-marker" />}
        <path d={d} className="r9-line" />
        {points.map((p) => <circle key={p.x} cx={x(p.x)} cy={y(p.y)} r={4} className={p.ok ? 'r9-dot' : 'r9-dot-off'} />)}
        {h && (
          <g pointerEvents="none">
            <line x1={x(h.x)} x2={x(h.x)} y1={T} y2={H - B} className="r9-cross" />
            <circle cx={x(h.x)} cy={y(h.y)} r={6} className={h.ok ? 'r9-dot' : 'r9-dot-off'} />
          </g>
        )}
      </svg>
      <div className="r9-tip" aria-live="polite">{h ? h.tip : ' '}</div>
    </figure>
  )
}

export function Legend({ items }: { items: { key: 'base' | 'galai'; label: string }[] }) {
  return (
    <div className="r9-legend">
      {items.map((i) => <span key={i.key}><i className={`r9-sw r9-${i.key}`} />{i.label}</span>)}
    </div>
  )
}

/** A table view of a chart, closed by default. */
export function TableView({ label, head, rows }: { label: string; head: ReactNode[]; rows: ReactNode[][] }) {
  return (
    <details className="r9-table">
      <summary>{label}</summary>
      <div className="r9-scroll" tabIndex={0}>
      <table>
        <thead><tr>{head.map((h, i) => <th key={i} className={i ? 'r' : ''}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? 'r' : ''}>{c}</td>)}</tr>)}</tbody>
      </table>
      </div>
    </details>
  )
}

function colPath(x: number, top: number, w: number, base: number) {
  const r = Math.min(4, (base - top) / 2, w / 2)
  return `M${x},${base} V${top + r} Q${x},${top} ${x + r},${top} H${x + w - r} Q${x + w},${top} ${x + w},${top + r} V${base} Z`
}

function niceTicks(lo: number, hi: number, n: number): number[] {
  const span = hi - lo || 1
  const step0 = span / n
  const mag = 10 ** Math.floor(Math.log10(step0))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) ?? 10 * mag
  const a = Math.floor(lo / step) * step
  const out = []
  for (let v = a; v <= hi + step * 0.999; v += step) out.push(+v.toFixed(10))
  return out
}
