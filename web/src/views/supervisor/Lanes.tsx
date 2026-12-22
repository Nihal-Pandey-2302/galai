import { Fragment, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { Band, Heat, Lost, Plan, Tod } from './types'
import { useI18n } from '../../shell'

const PX = 13          // px per 15-min slot when zoomed in (and in print); the whole day scrolls sideways on a phone
const LABEL = 56
const ZONE_H = 22
const LANE_H = 50
const BAR_Y = 20       // bar top inside a lane (time label above it)
const BAR_H = 22
const AXIS_H = 36

/** The day's horizontal scale, shared by the lanes and the load chart under them: slots a..b, px per slot,
 *  the label column on the left. `compact`: the whole shift squeezed into a phone's width (no times on bars). */
export type Geom = { a: number; b: number; px: number; label: number; compact: boolean }
export const gx = (g: Geom, s: number) => g.label + (s - g.a) * g.px
export const gw = (g: Geom) => g.label + (g.b - g.a) * g.px + 8

/** The width of an element, followed as it changes (0 before the first layout). */
export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [w, setW] = useState(0)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    setW(el.clientWidth)
    const ro = new ResizeObserver(() => setW(el.clientWidth))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return [ref, w] as const
}

/** The scale for slots a..b in `width` px: the whole span fits unless zoomed (then 13 px per slot). */
export function fitGeom(a: number, b: number, width: number, zoom: boolean, maxPx = PX): Geom {
  if (zoom || width <= 0) return { a, b, px: PX, label: LABEL, compact: false }
  const narrow = width < 560
  const label = narrow ? 36 : LABEL      // room for the load chart's kVA ticks left of its plot
  const px = Math.min(maxPx, Math.max(3, (width - label - 8) / (b - a)))
  return { a, b, px, label, compact: px < 9 }
}

/** Window of the timeline: whole hours around the shift and every heat's busy span. */
export function span(plan: Plan): [number, number] {
  const a = Math.min(...plan.window.map((w) => w[0]), ...plan.heats.map((h) => h.first_slot))
  const b = Math.max(...plan.window.map((w) => w[1]), ...plan.heats.map((h) => h.free_slot))
  return [Math.floor(a / 4) * 4, Math.ceil(b / 4) * 4]
}

/** Band pieces on the plan's timeline (slots past 96 are the next morning). */
export function bandPieces(bands: Band[], a: number, b: number) {
  const out: { band: Band; s: number; e: number }[] = []
  for (let day = Math.floor(a / 96); day * 96 < b; day++) {
    for (const band of bands) {
      const s = Math.max(a, day * 96 + band.start_h * 4)
      const e = Math.min(b, day * 96 + band.end_h * 4)
      if (e > s) out.push({ band, s, e })
    }
  }
  return out
}

const meltEnd = (h: Heat) => h.tap_slot - h.hold_min / 15

/** The sun's shape behind the lanes (P7): the served PV kW per slot, drawn as a step outline scaled to
 *  the day's own peak. Only a picture of when the sun is up; the figures are said in words elsewhere. */
function sunPath(pv: number[], a: number, b: number, x: (s: number) => number, top: number, bottom: number): string | null {
  const peak = Math.max(...pv)
  if (!(peak > 0)) return null
  const y = (s: number) => bottom - (pv[((s % 96) + 96) % 96] / peak) * (bottom - top)
  let d = `M${x(a)},${bottom}`
  for (let s = a; s < b; s++) d += `L${x(s)},${y(s)}L${x(s + 1)},${y(s)}`
  return `${d}L${x(b)},${bottom}Z`
}

// On a wide screen the whole day fits the card (scaled, labels inside); on a phone it scrolls at a fixed scale.
const WIDE = '(min-width: 720px)'
const useWide = () => useSyncExternalStore(
  (f) => { const m = matchMedia(WIDE); m.addEventListener('change', f); return () => m.removeEventListener('change', f) },
  () => matchMedia(WIDE).matches, () => false)

/** A band's label: its kind and what it adds to each billed unit, as the tariff says (tod.bands[].adder_rs). */
export function bandText(t: (k: string, v?: Record<string, string | number>) => string, fmt: { rs: (v: number, d?: number) => string },
                         band: Band, unit: string): string {
  const kind = t(`supervisor.lanes.${band.kind}`)
  if (!band.adder_rs) return kind
  return t(band.adder_rs < 0 ? 'supervisor.lanes.bandLess' : 'supervisor.lanes.bandMore',
           { band: kind, rs: fmt.rs(Math.abs(band.adder_rs), 2), unit })
}

export function Lanes({ plan, tod, furnaces, now, onPick, print = false, geom }: {
  plan: Plan; tod: Tod; furnaces: string[]; now?: number | null; onPick?: (h: Heat) => void; print?: boolean
  /** a shared scale (DayChart): drawn at its own pixel size, the parent scrolls when zoomed */
  geom?: Geom
}) {
  const { t, fmt } = useI18n()
  const scroller = useRef<HTMLDivElement>(null)
  const wide = useWide()
  const fit = geom ? true : wide || print
  const [a, b] = geom ? [geom.a, geom.b] : span(plan)
  const px = geom?.px ?? PX
  const labelW = geom?.label ?? LABEL
  const compact = geom?.compact ?? false
  const x = (s: number) => labelW + (s - a) * px
  // every heat shows its number: on its melt bar, in smaller digits when the bar is short, or (a phone, a very
  // short bar) above it, for which compact lanes keep a row
  const idOf = (h: Heat) => (compact ? h.id.replace(/^H/, '') : h.id)
  const idFit = (h: Heat): 'on' | 'small' | 'above' => {
    const w = x(meltEnd(h)) - x(h.start_slot)
    const n = idOf(h).length
    return w > n * 7 + 4 ? 'on' : w > n * 5.6 + 2 ? 'small' : 'above'
  }
  const above = compact && plan.heats.some((h) => idFit(h) === 'above')
  // the usual day's heats (served with a fresh plan), a faint strip under each lane's own heats
  const usual = plan.usual_heats ?? []
  const usualH = usual.length ? (compact ? 5 : 6) : 0
  const laneH = (compact ? (above ? 44 : 34) : geom ? 58 : LANE_H) + (usual.length ? usualH + 4 : 0)
  const barY = compact ? (above ? 16 : 6) : BAR_Y + (geom ? 4 : 0)
  const barH = compact ? 22 : geom ? 26 : BAR_H
  const W = labelW + (b - a) * px + 8
  const laneY = (i: number) => ZONE_H + 6 + i * laneH
  const axisH = compact ? 30 : AXIS_H
  const H = laneY(furnaces.length) + axisH
  const inShift = (s: number) => plan.window.some(([p, q]) => s >= p && s < q)
  // the next heat to start: outlined (a plan with a "now" only)
  const next = now == null ? undefined
    : plan.heats.filter((h) => h.status === 'planned' && h.start_slot >= now).sort((p, q) => p.start_slot - q.start_slot)[0]?.id
  const hourStep = px * 4 < 18 ? 4 : px * 4 < 40 ? 2 : 1

  // open the day at "now" on a phone
  useEffect(() => {
    const el = scroller.current
    if (el && now != null && !fit) el.scrollLeft = Math.max(0, x(now) - el.clientWidth / 3)
  }, [now, fit]) // eslint-disable-line react-hooks/exhaustive-deps

  // "now" from under the band strip (its labels stay whole) to above its own word, broken where a heat's
  // time label sits on it
  const nowIn = now != null && now >= a && now <= b
  const nowSegments = (): [number, number][] => {
    const nx = x(now!)
    const gaps = compact ? [] : furnaces.flatMap((f, i) => plan.heats.filter((h) => h.furnace === f).flatMap((h) => {
      const lx = x(h.cold ? h.first_slot : h.start_slot)
      const lw = (h.cold ? h.first : h.start).length * 7.4
      const top = laneY(i) + barY - 19
      return nx >= lx - 3 && nx <= lx + lw + 3 ? [[top, top + 20] as [number, number]] : []      // to the bar's top
    }))
    // and around an hour's number on the axis
    const hourGap = hours.some((s) => Math.abs(x(s) - nx) <= 9) ? [[H - axisH + 3, H - axisH + 19] as [number, number]] : []
    gaps.push(...hourGap)
    gaps.sort((p, q) => p[0] - q[0])
    const out: [number, number][] = []
    let from = ZONE_H + 2
    for (const [p, q] of gaps) { if (p > from) out.push([from, p]); from = Math.max(from, q) }
    out.push([from, H - 14])
    return out.filter(([p, q]) => q - p >= 8)      // no stub between the band strip and a label
  }
  const lost = (f: string): Lost[] => plan.lost.filter((l) => l.furnace === f)
  const hours = Array.from({ length: Math.floor((b - a) / 4) + 1 }, (_, i) => a + i * 4).filter((s) => ((s - a) / 4) % hourStep === 0)

  const svg = (
      <svg width={geom ? W : fit ? '100%' : W} height={geom ? H : fit ? undefined : H} viewBox={`0 0 ${W} ${H}`}
        role="group" aria-label={t('supervisor.lanes.aria', { n: plan.heats.length })}>
        <defs>
          <pattern id="sv-hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="5" height="5" fill="var(--galai-soft)" />
            <line x1="0" y1="0" x2="0" y2="5" stroke="var(--galai)" strokeWidth="1.6" />
          </pattern>
          <pattern id="sv-dear" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="var(--sv-band-dear)" />
            <line x1="0" y1="0" x2="0" y2="6" stroke="var(--ink-3)" strokeWidth="1" opacity=".35" />
          </pattern>
        </defs>

        {/* ToD bands: a labelled strip on top (the band and its rupees per billed unit) and the background of every lane */}
        {bandPieces(tod.bands, a, b).map(({ band, s, e }) => {
          const fill = band.kind === 'dear' ? 'url(#sv-dear)' : band.kind === 'cheap' ? 'var(--sv-band-cheap)' : 'var(--band-normal)'
          const w = x(e) - x(s)
          const full = bandText(t, fmt, band, tod.billing_unit)
          const short = t(`supervisor.lanes.${band.kind}`)
          const label = full.length * 6.2 + 10 < w ? full : short.length * 6.6 + 8 < w ? short : ''
          return (
            <g key={`${s}-${band.zone}`}>
              <rect className="sv-band" x={x(s)} y={ZONE_H + 2} width={w} height={H - ZONE_H - axisH} fill={fill} opacity={0.55} />
              <rect x={x(s)} y={2} width={w} height={ZONE_H - 4} fill={fill} stroke="var(--line)" rx={3}><title>{full}</title></rect>
              {label && (
                <text x={x(s) + w / 2} y={ZONE_H - 7} textAnchor="middle" className="sv-zone">{label}</text>
              )}
            </g>
          )
        })}

        {/* outside the shift: greyed */}
        {Array.from({ length: b - a }, (_, i) => a + i).filter((s) => !inShift(s)).map((s) => (
          <rect key={`o${s}`} x={x(s)} y={ZONE_H + 2} width={px} height={H - ZONE_H - axisH} fill="var(--surface-2)" opacity={0.75} />
        ))}

        {/* own solar (P7): when the sun is up, behind the heats */}
        {plan.numbers.pv && (() => {
          const d = sunPath(plan.numbers.pv.pv_kw, a, b, x, ZONE_H + 10, H - axisH)
          return d && <path className="sv-sun" d={d} />
        })()}

        {/* hour grid and times */}
        {hours.map((s) => (
          <g key={`h${s}`}>
            <line x1={x(s)} x2={x(s)} y1={ZONE_H + 2} y2={H - axisH} stroke="var(--line)" />
            <text x={x(s)} y={H - axisH + 15} textAnchor="middle" className="sv-axis">{String(Math.floor(s / 4) % 24).padStart(2, '0')}</text>
          </g>
        ))}

        {nowIn && (
          <g className="sv-now">
            {nowSegments().map(([p, q]) => <line key={p} x1={x(now!)} x2={x(now!)} y1={p} y2={q} />)}
          </g>
        )}

        {furnaces.map((f, i) => {
          const y = laneY(i)
          return (
            <g key={f}>
              <line x1={labelW} x2={W} y1={y + laneH - 2} y2={y + laneH - 2} stroke="var(--line)" />
              {fit && <text x={compact ? 4 : 4} y={y + barY + barH / 2 + (compact ? 5 : 6)} className={`sv-lane-label${compact ? ' compact' : ''}`}>{f}</text>}

              {usual.length > 0 && (
                <g className="sv-usual" aria-hidden="true">
                  {usual.filter((h) => h.furnace === f).map((h) => (
                    <rect key={h.id} x={x(h.first_slot)} y={y + barY + barH + 3} width={Math.max(x(h.tap_slot) - x(h.first_slot), 2)}
                      height={usualH} rx={usualH / 2}><title>{t('supervisor.lanes.usualHeat', { start: h.cold ? h.first : h.start, tap: h.tap })}</title></rect>
                  ))}
                </g>
              )}

              {lost(f).map((l) => (
                <g key={`l${l.start_slot}`} className="sv-lost">
                  <rect x={x(l.start_slot)} y={y + barY} width={Math.max(x(l.stopped_slot) - x(l.start_slot), 4)} height={barH} rx={4} />
                  <line x1={x(l.stopped_slot)} x2={x(l.stopped_slot)} y1={y + barY - 4} y2={y + barY + barH + 4} />
                </g>
              ))}

              {plan.heats.filter((h) => h.furnace === f).map((h) => {
                const me = meltEnd(h)
                const cls = `sv-heat ${h.status}${h.id === next ? ' next' : ''}`
                const label = h.cold ? h.first : h.start
                const meltW = x(me) - x(h.start_slot)
                const id = idOf(h)
                const fitId = idFit(h)
                // The bar is the button and carries the heat's name; its time and id are drawn beside it,
                // hidden from assistive tech, so the name is not checked against two separate SVG texts
                // (axe label-content-name-mismatch). A tap on a label still opens the heat.
                return (
                  <Fragment key={h.id}>
                  <g className={cls} onClick={onPick && (() => onPick(h))} role={onPick ? 'button' : 'img'}   // on paper a picture with its name
                    tabIndex={onPick ? 0 : undefined} onKeyDown={onPick && ((e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onPick(h) } })}   // no default: Enter would also press the sheet's Close
                    aria-label={`${label} ${h.id}, ${t('supervisor.furnace', { f: h.furnace })}`}>
                    {h.cold && <rect className="reheat" x={x(h.first_slot)} y={y + barY} width={x(h.start_slot) - x(h.first_slot)} height={barH} rx={3} />}
                    <rect className="melt" x={x(h.start_slot)} y={y + barY} width={meltW} height={barH} rx={3} />
                    {h.hold_min > 0 && <rect className="hold" x={x(me)} y={y + barY + 6} width={x(h.tap_slot) - x(me)} height={barH - 12} />}
                    <line className="recharge" x1={x(h.tap_slot)} x2={x(h.free_slot)} y1={y + barY + barH / 2} y2={y + barY + barH / 2} />
                    {!compact && <circle className="tap" cx={x(h.tap_slot)} cy={y + barY + barH / 2} r={3.5} />}
                  </g>
                  <g className={`sv-heat-labels ${h.status}`} aria-hidden="true" onClick={onPick && (() => onPick(h))}>
                    {!compact && <text x={x(h.cold ? h.first_slot : h.start_slot)} y={y + barY - 5} className="sv-time">{label}</text>}
                    {fitId === 'above' && compact ? (
                      <text x={(x(h.start_slot) + x(me)) / 2} y={y + barY - 3} textAnchor="middle" className="sv-heat-id above">{id}</text>
                    ) : (
                      <text x={(x(h.start_slot) + x(me)) / 2} y={y + barY + barH / 2 + (fitId === 'on' ? 4 : 3)} textAnchor="middle"
                        className={`sv-heat-id${fitId === 'on' ? '' : ' small'}`}>{id}</text>
                    )}
                  </g>
                  </Fragment>
                )
              })}
            </g>
          )
        })}

        {nowIn && (
          <g className="sv-now">
            <text x={x(now!)} y={H - 3} textAnchor="middle">{t('supervisor.lanes.now')}</text>
          </g>
        )}
      </svg>
  )
  if (geom) return svg
  return (
    <div className="sv-lanes-wrap">
    <div className={`sv-lanes ${fit ? 'fit' : ''}`} ref={scroller}>{svg}</div>
      {!fit && (
        <div className="sv-lane-pins" aria-hidden="true">
          {furnaces.map((f, i) => (
            <span key={f} style={{ top: laneY(i) + barY - 3, height: barH + 6 }}>{f}</span>
          ))}
        </div>
      )}
    </div>
  )
}

/** Does the day's span have a normal-rate band? (The legend names it: on a phone its strip has no room for a word.) */
export const hasNormal = (tod: Tod, a: number, b: number) => bandPieces(tod.bands, a, b).some((p) => p.band.kind === 'normal')

export function LanesLegend({ solar = false, normal = false, usual = false }: { solar?: boolean; normal?: boolean; usual?: boolean }) {
  const { t } = useI18n()
  return (
    <div className="sv-legend">
      <span><i className="sw reheat" />{t('supervisor.lanes.legendReheat')}</span>
      <span><i className="sw melt" />{t('supervisor.lanes.legendMelt')}</span>
      <span><i className="sw hold" />{t('supervisor.lanes.legendHold')}</span>
      <span><i className="sw recharge" />{t('supervisor.lanes.legendTap')}</span>
      {usual && <span><i className="sw usual" />{t('supervisor.lanes.legendUsual')}</span>}
      {normal && <span><i className="sw normal" />{t('supervisor.lanes.normal')}</span>}
      <span><i className="sw cheap" />{t('supervisor.lanes.cheap')}</span>
      <span><i className="sw dear" />{t('supervisor.lanes.dear')}</span>
      {solar && <span><i className="sw sun" />{t('supervisor.lanes.legendSun')}</span>}
    </div>
  )
}
