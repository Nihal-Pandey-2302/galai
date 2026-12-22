import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { placeLimit, placeMarks } from './chartLabels'
import { fitGeom, gw, gx, hasNormal, Lanes, LanesLegend, span, useWidth, type Geom } from './Lanes'
import { slotClock } from './store'
import type { Heat, MdAlert, Plan, Tod } from './types'
import { ProvChip, useI18n } from '../../shell'

type Line = { kva: number; label: string; short: string; tone: 'cap' | 'billed' }
type Mark = { slot: number; label: string; tone?: 'alert' | 'trip' }

const TOP = 40          // room for the limit lines' labels and the alert's point label (plus a row per stacked mark label)
const AXIS = 22
const ROW = 16         // a row of mark labels (a line of text is 15 px tall in Devanagari)

/** A round step for about three gridlines up to `top` (only the scale: no figure is computed). */
function step(top: number): number {
  for (const s of [50, 100, 200, 250, 500, 1000, 2000, 2500, 5000]) if (top / s <= 4) return s
  return 10000
}

/** The drawn width of each label, read from hidden copies after the browser lays them out (an estimate from
 *  the character count until then, and where SVG text cannot be measured). Keyed by `kind|text`. */
function useLabelWidths(svg: RefObject<SVGSVGElement | null>) {
  const [w, setW] = useState<Record<string, number>>({})
  useLayoutEffect(() => {
    const el = svg.current
    if (!el) return
    const next: Record<string, number> = {}
    el.querySelectorAll<SVGTextElement>('[data-m]').forEach((t) => {
      try { const v = t.getComputedTextLength(); if (v > 0) next[t.dataset.m!] = v } catch { /* not measurable here */ }
    })
    if (Object.entries(next).some(([k, v]) => Math.abs((w[k] ?? -1) - v) > 0.5)) setW((o) => ({ ...o, ...next }))
  })
  return (kind: string, text: string, perChar: number) => w[`${kind}|${text}`] ?? text.length * perChar
}

/** kVA per 15 minutes on the day's hours: a step line (orange for the plan, ink for the meter), the limits as
 *  dashed lines with their labels, the alert's point, marks (the meter's alert and trip) and "now". Every value
 *  is served (plan numbers.load_kva, rig frames' meter.kva, plan.cd, md_alerts[]); the chart only places them.
 *  Lines first, text last, so no line is drawn over a label. */
export function LoadChart({ geom, values, lines, point, marks = [], now, aria, kind, table }: {
  geom: Geom; values: (number | null)[]; lines: Line[]
  point?: { slot: number; kva: number; label: string } | null; marks?: Mark[]; now?: number | null
  aria: string; kind: 'plan' | 'meter'
  table: { summary: string; head: [string, string] }
}) {
  const { fmt } = useI18n()
  const svgRef = useRef<SVGSVGElement>(null)
  const width = useLabelWidths(svgRef)
  const W = gw(geom)
  const plotL = geom.label + 4
  const plotR = W - 10

  // the marks' labels: beside their lines, on as many rows as keep them apart
  const markX = marks.map((m) => gx(geom, m.slot))
  // above the plot nothing else is drawn, so a mark's label may reach over the tick gutter on the left
  const placed = placeMarks(markX, marks.map((m) => width('mark', m.label, 6.6)), 4, plotR)
  const rowsUp = Math.max(0, ...placed.map((p) => p.row))
  const top0 = TOP + rowsUp * ROW
  const H = (geom.compact ? 120 : 150) + top0 + AXIS
  const all = [...values.filter((v): v is number => v != null), ...lines.map((l) => l.kva), ...(point ? [point.kva] : [])]
  const top = Math.max(1, ...all) * 1.08
  const y = (v: number) => top0 + (1 - v / top) * (H - top0 - AXIS)
  const st = step(top)
  const ticks = Array.from({ length: Math.floor(top / st) + 1 }, (_, i) => i * st)
  const hourStep = geom.px * 4 < 18 ? 4 : geom.px * 4 < 40 ? 2 : 1
  const hours = Array.from({ length: Math.floor((geom.b - geom.a) / 4) + 1 }, (_, i) => geom.a + i * 4)
    .filter((s) => ((s - geom.a) / 4) % hourStep === 0)

  // the step line, split where there is no reading yet
  const runs: string[] = []
  let d = ''
  values.forEach((v, i) => {
    const s = geom.a + i
    if (v == null) { if (d) runs.push(d); d = ''; return }
    d += `${d ? 'L' : 'M'}${gx(geom, s)},${y(v)}L${gx(geom, s + 1)},${y(v)}`
  })
  if (d) runs.push(d)
  const area = kind === 'plan' && runs.length === 1 && values.length
    ? `${runs[0]}L${gx(geom, geom.a + values.length)},${y(0)}L${gx(geom, geom.a)},${y(0)}Z` : null

  // limit labels, right-aligned: the full wording unless it would take most of the plot's width; clear of the
  // marks' and now's lines where a gap is wide enough; above the line, or under it when the alert's point or
  // the label above would touch it
  const px = point ? gx(geom, point.slot) + geom.px / 2 : 0
  const nowX = now != null && now >= geom.a && now <= geom.b ? gx(geom, now) : null
  const obstacles = [...markX, ...(nowX != null ? [nowX] : [])]
  const plotW = W - 8 - geom.label
  const sorted = [...lines].sort((p, q) => q.kva - p.kva)
  const limitPlace = sorted.map((l) => {
    const full = { text: l.label, w: width(`limit-${l.tone}`, l.label, 6.3) }
    const short = { text: l.short, w: width(`limit-${l.tone}`, l.short, 6.3) }
    return placeLimit(full.w > plotW * 0.6 ? [short] : [full, short], obstacles, plotL, plotR)
  })
  const markY = (row: number) => top0 - 14 - row * ROW
  const labelY: number[] = []
  sorted.forEach((l, i) => {
    const x0 = limitPlace[i].end - width(`limit-${l.tone}`, limitPlace[i].text, 6.3)
    const nearPoint = (v: number) => !!point && px >= x0 - 30 && Math.abs(v - 4 - y(point.kva)) < 16
    // a mark's label above the plot (its glyphs reach about 5 px under its baseline, a limit's about 13 above)
    const nearMark = (v: number) => placed.some((m) => m.x0 < limitPlace[i].end && x0 < m.x1 && v - 13 < markY(m.row) + 5)
    let v = y(l.kva) - 4
    if (nearPoint(v) || nearMark(v) || (i > 0 && Math.abs(v - labelY[i - 1]) < 13)) v = y(l.kva) + 13
    labelY.push(v)
  })
  // the point's label beside it, or in the top margin when a limit's label is on the same height
  const pY = point ? (labelY.some((v) => Math.abs(v - (y(point.kva) + 4)) < 14) ? 14 : y(point.kva) + 4) : 0
  // keep the point's label inside the chart: beside the point, or ending at the right edge
  const pW = point ? width('point', point.label, 6.4) : 0
  const pRight = point ? px + 8 + pW <= W - 8 : true
  const pX = pRight ? px + 8 : Math.max(pW + 4, Math.min(px - 8, W - 8))
  const rows = values.map((v, i) => [geom.a + i, v] as const).filter(([, v]) => v != null)

  return (
    <>
      <svg ref={svgRef} width={W} height={H} viewBox={`0 0 ${W} ${H}`} className={`sv-load ${kind}`} role="img" aria-label={aria}>
        {ticks.map((v) => (
          <g key={v} className="sv-load-grid">
            <line x1={geom.label} x2={W - 8} y1={y(v)} y2={y(v)} />
            {v > 0 && <text x={geom.label - 4} y={y(v) + 4} textAnchor="end" className="sv-tick">{fmt.num(v)}</text>}
          </g>
        ))}
        {hours.map((s) => (
          <text key={s} x={gx(geom, s)} y={H - 6} textAnchor="middle" className="sv-axis">{String(Math.floor(s / 4) % 24).padStart(2, '0')}</text>
        ))}
        {area && <path className="sv-load-area" d={area} />}
        {runs.map((r, i) => <path key={i} className="sv-load-line" d={r} />)}
        {sorted.map((l) => (
          <g key={l.tone} className={`sv-limit ${l.tone}`}>
            <line x1={geom.label} x2={W - 8} y1={y(l.kva)} y2={y(l.kva)}><title>{l.label}</title></line>
          </g>
        ))}
        {marks.map((m, i) => (
          <g key={`${m.tone}-${m.slot}`} className={`sv-mark ${m.tone ?? ''}`}>
            <line x1={markX[i]} x2={markX[i]} y1={top0 - 6} y2={H - AXIS}><title>{m.label}</title></line>
          </g>
        ))}
        {nowX != null && <line className="sv-load-now" x1={nowX} x2={nowX} y1={top0 - 6} y2={H - AXIS} />}
        {point && (
          <g className="sv-load-point">
            <line x1={px} x2={px} y1={y(point.kva)} y2={H - AXIS} />
            <circle cx={px} cy={y(point.kva)} r={5}><title>{point.label}</title></circle>
          </g>
        )}
        {/* text over every line */}
        {sorted.map((l, i) => (
          <g key={`t-${l.tone}`} className={`sv-limit ${l.tone}`}>
            <text x={limitPlace[i].end} y={labelY[i]} textAnchor="end">{limitPlace[i].text}</text>
          </g>
        ))}
        {marks.map((m, i) => (
          <g key={`t-${m.tone}-${m.slot}`} className={`sv-mark ${m.tone ?? ''}`}>
            <text x={placed[i].anchor === 'start' ? placed[i].x0 : placed[i].x1} y={markY(placed[i].row)}
              textAnchor={placed[i].anchor}>{m.label}</text>
          </g>
        ))}
        {point && (
          <g className="sv-load-point">
            <text x={pX} y={pY} textAnchor={pRight ? 'start' : 'end'}>{point.label}</text>
          </g>
        )}
        {/* hidden copies, measured once drawn, so the placing above uses true widths in every language */}
        <g visibility="hidden" aria-hidden="true">
          {sorted.map((l) => (
            <g key={`m-${l.tone}`} className={`sv-limit ${l.tone}`}>
              <text data-m={`limit-${l.tone}|${l.label}`}>{l.label}</text>
              <text data-m={`limit-${l.tone}|${l.short}`}>{l.short}</text>
            </g>
          ))}
          {marks.map((m) => <g key={`m-${m.tone}-${m.slot}`} className={`sv-mark ${m.tone ?? ''}`}><text data-m={`mark|${m.label}`}>{m.label}</text></g>)}
          {point && <g className="sv-load-point"><text data-m={`point|${point.label}`}>{point.label}</text></g>}
        </g>
      </svg>
      <details className="sv-table-alt">
        <summary>{table.summary}</summary>
        <div className="tbl-wrap">
          <table>
            <thead><tr><th>{table.head[0]}</th><th className="r">{table.head[1]}</th></tr></thead>
            <tbody>{rows.map(([s, v]) => <tr key={s}><td className="num">{slotClock(s)}</td><td className="r num">{fmt.kva(v!)}</td></tr>)}</tbody>
          </table>
        </div>
      </details>
    </>
  )
}

/** The two limits drawn on both kVA charts: the contract demand less margin and the plan's billed demand. */
function limits(plan: Plan, t: ReturnType<typeof useI18n>['t'], fmt: ReturnType<typeof useI18n>['fmt']): Line[] {
  const out: Line[] = []
  if (plan.cd) {
    const kva = fmt.kva(plan.cd.cap_kva)
    out.push({ kva: plan.cd.cap_kva, label: t('supervisor.load.cap', { kva }), short: t('supervisor.load.capShort', { kva }), tone: 'cap' })
  }
  const b = plan.numbers.billing_demand_kva
  if (b != null) {
    out.push({ kva: b, label: t('supervisor.load.billed', { kva: fmt.kva(b) }), short: t('supervisor.load.billedShort', { kva: fmt.kva(b) }), tone: 'billed' })
  }
  return out
}

/** The plan's load, slot by slot on the lanes' scale, against the contract demand less margin and the
 *  billed demand, with the alert's "if it starts now" point. Nothing shown when the plan has no load_kva. */
function PlanLoad({ plan, alert, geom, now }: { plan: Plan; alert?: MdAlert | null; geom: Geom; now: number | null }) {
  const { t, fmt } = useI18n()
  const kva = plan.numbers.load_kva
  if (!kva || kva.length !== 96) return null
  const values = Array.from({ length: geom.b - geom.a }, (_, i) => kva[(((geom.a + i) % 96) + 96) % 96])
  const lines: Line[] = []
  lines.push(...limits(plan, t, fmt))
  const due: Heat | undefined = alert ? plan.heats.find((h) => h.id === alert.heat_id) : undefined
  const point = alert && due ? {
    slot: due.start_slot, kva: alert.start_now_kva,
    label: t('supervisor.load.alert', { time: alert.planned_start, f: alert.furnace, kva: fmt.kva(alert.start_now_kva) }),
  } : null
  return (
    <div className="sv-load-wrap">
      <div className="sv-load-title">{t('supervisor.load.title')}</div>
      <LoadChart geom={geom} values={values} lines={lines} point={point} now={now} kind="plan"
        aria={t('supervisor.load.aria', { peak: fmt.kva(plan.numbers.peak_kva) })}
        table={{ summary: t('supervisor.load.table'), head: [t('supervisor.load.colTime'), t('supervisor.load.colKva')] }} />
      <p className="sv-s">{t('supervisor.load.note')}</p>
    </div>
  )
}

/** "The day": the lanes and, under them on the same hours, the planned load. The whole shift fits the card;
 *  "Zoom in" draws it at full scale, scrolled sideways (opened at now). */
export function DayChart({ plan, tod, furnaces, now, onPick, alert, extra }: {
  plan: Plan; tod: Tod; furnaces: string[]; now: number | null; onPick: (h: Heat) => void; alert?: MdAlert | null; extra?: ReactNode
}) {
  const { t } = useI18n()
  const [box, width] = useWidth<HTMLDivElement>()
  const [zoom, setZoom] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)
  const [a, b] = span(plan)
  const geom = fitGeom(a, b, width, zoom)
  const canZoom = zoom || fitGeom(a, b, width, false).px < 13
  useEffect(() => {
    const el = scroller.current
    if (el && zoom && now != null) el.scrollLeft = Math.max(0, gx(geom, now) - el.clientWidth / 3)
  }, [zoom]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <section className="card sv-card sv-day">
      <div className="sv-day-head">
        <h2 className="sv-h2">{t('supervisor.lanes.title')} <ProvChip kind="model" /></h2>
        {canZoom && width > 0 && (
          <button type="button" className="sv-link" aria-pressed={zoom} onClick={() => setZoom(!zoom)}>
            {zoom ? t('supervisor.lanes.fit') : t('supervisor.lanes.zoom')}
          </button>
        )}
      </div>
      <div ref={box} className="sv-day-box">
        {width > 0 && (
          <div ref={scroller} className={`sv-day-scroll${zoom ? ' zoomed' : ''}`}>
            <Lanes plan={plan} tod={tod} furnaces={furnaces} now={now} onPick={onPick} geom={geom} />
            <div className="sv-pin" style={{ width }}><LanesLegend solar={!!plan.numbers.pv} normal={hasNormal(tod, a, b)} usual={!!plan.usual_heats?.length} /></div>
            <PlanLoad plan={plan} alert={alert} geom={geom} now={now} />
          </div>
        )}
      </div>
      {zoom && <p className="sv-hint only-touch">{t('supervisor.lanes.scroll')}</p>}
      {extra}
    </section>
  )
}

/** The Meter's day so far: metered kVA by slot (the rig's frames or readings, as served) on the plan's hours,
 *  with the same two limits as the plan's load and marks at the alert and the trip. */
export function MeterDay({ plan, bySlot, marks, now, children }: {
  plan: Plan; bySlot: Record<number, number>; marks: Mark[]; now: number; children?: ReactNode
}) {
  const { t, fmt } = useI18n()
  const [box, width] = useWidth<HTMLDivElement>()
  const [a, b] = span(plan)
  const geom = fitGeom(a, b, width, false, 40)      // no lanes above it: the curve fills the card
  const values = Array.from({ length: b - a }, (_, i) => (a + i <= now ? bySlot[a + i] ?? null : null))
  const lines: Line[] = []
  lines.push(...limits(plan, t, fmt))
  return (
    <section className="card sv-card sv-day">
      <div className="sv-day-head"><h2 className="sv-h2">{t('supervisor.live.dayTitle')} <ProvChip kind="synthetic" /></h2></div>
      {children}
      <div ref={box} className="sv-day-box">
        {width > 0 && (
          <div className="sv-day-scroll">
            <LoadChart geom={geom} values={values} lines={lines} marks={marks} now={now} kind="meter"
              aria={t('supervisor.live.curveAria', { time: slotClock(now) })}
              table={{ summary: t('supervisor.load.table'), head: [t('supervisor.live.colTime'), t('supervisor.load.colKva')] }} />
          </div>
        )}
      </div>
    </section>
  )
}
