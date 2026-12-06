// Small shared pieces every screen uses. Styles in index.css (classes g-*).
import { Component, useEffect, useLayoutEffect, useRef, useState, type ErrorInfo, type ReactNode } from 'react'
import { ApiError } from './api/types'
import { REPO, RUN_LOCALLY } from './demo'
import { useI18n } from './i18n'
import { activeSection, labelLeft, placeEnds } from './geometry'
import { useOpenForPrint } from './print'
import { useSession } from './session'

/** A screen: heading, line under it, actions, then the content. A reading page stays 760 px and centred;
 *  `wide` uses the whole 1200 px frame (lists and tables, such as Units). */
export function Page({ title, sub, actions, wide, unitLine, children }: {
  title: ReactNode; sub?: ReactNode; actions?: ReactNode; wide?: boolean
  /** the line under the title is the unit's name: inside a unit the unit bar shows it, so it prints but is not repeated on screen */
  unitLine?: boolean; children: ReactNode
}) {
  return (
    <section className={`g-page${wide ? ' g-page-wide' : ''}`}>
      <header className="g-page-head">
        <div>
          <h1 className="g-h1">{title}</h1>
          {sub && <p className={`g-sub${unitLine ? ' g-unit-line' : ''}`}>{sub}</p>}
        </div>
        {actions && <div className="g-actions">{actions}</div>}
      </header>
      {children}
    </section>
  )
}

export function Card({ title, children, tone }: { title?: ReactNode; children: ReactNode; tone?: 'galai' | 'base' | 'warn' }) {
  return (
    <div className={`g-card${tone ? ` g-card-${tone}` : ''}`}>
      {title && <h2 className="g-h2">{title}</h2>}
      {children}
    </div>
  )
}

/** Marks where a number comes from. 'model' until a bill measures it (docs/PRODUCT.md 9). */
export function Marker({ kind }: { kind: 'model' | 'measured' | 'synthetic' | 'assumption' }) {
  const { t } = useI18n()
  return <span className={`g-marker g-marker-${kind}`} title={t(`common.marker.${kind}Tip`)}>{t(`common.marker.${kind}`)}</span>
}

export function Stat({ label, value, marker, note }: { label: ReactNode; value: ReactNode; marker?: 'model' | 'measured' | 'synthetic' | 'assumption'; note?: ReactNode }) {
  return (
    <div className="g-stat">
      <div className="g-stat-label">{label}{marker && <> <Marker kind={marker} /></>}</div>
      <div className="g-stat-value">{value}</div>
      {note && <div className="g-stat-note">{note}</div>}
    </div>
  )
}

export function Button({ variant = 'primary', ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'quiet' | 'danger' }) {
  return <button {...p} className={`g-btn g-btn-${variant}${p.className ? ` ${p.className}` : ''}`} />
}

export function LinkButton({ href, variant = 'primary', children }: { href: string; variant?: 'primary' | 'quiet'; children: ReactNode }) {
  return <a className={`g-btn g-btn-${variant}`} href={`#${href}`}>{children}</a>
}

export function Loading() {
  const { t } = useI18n()
  return <p className="g-muted" role="status">{t('common.loading')}</p>
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="g-empty">{children}</p>
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useI18n()
  const code = error instanceof ApiError ? error.code : 'error'
  const known = ['needs_server', 'network', 'not_found', 'bad_login', 'read_only', 'zones_dont_add_up', 'expired', 'busy', 'no_bills']
  const wait = error instanceof ApiError ? error.retryAfter : undefined
  return (
    <div className="g-error" role="alert">
      <p>{known.includes(code) ? t(`common.error.${code}`, { s: wait ?? 60 }) : t('common.error.other')}
        {code === 'needs_server' && <> <a href={RUN_LOCALLY} target="_blank" rel="noreferrer">{t('common.runLocally')}</a></>}</p>
      {error instanceof Error && <p className="g-tiny">{error.message}</p>}
      {onRetry && <Button variant="quiet" onClick={onRetry}>{t('common.retry')}</Button>}
    </div>
  )
}

/** Advanced settings: shown to auditors only, closed by default (docs/PRODUCT.md 9). */
export function Drawer({ title, children, open }: { title: ReactNode; children: ReactNode; open?: boolean }) {
  const { role } = useSession()
  if (role !== 'auditor') return null
  return (
    <details className="g-drawer" open={open}>
      <summary>{title}</summary>
      <div className="g-drawer-body">{children}</div>
    </details>
  )
}

/** Puts focus on the heading when a screen opens, for screen readers and keyboards. */
export function useFocusHeading() {
  const ref = useRef<HTMLHeadingElement>(null)
  useEffect(() => { ref.current?.focus() }, [])
  return ref
}

/** A screen that throws shows this instead of a blank page; the error still reaches the console. */
export class ScreenBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  componentDidCatch(error: Error, info: ErrorInfo) { console.error('screen failed:', error, info.componentStack) }
  render() { return this.state.failed ? <ScreenFailed /> : this.props.children }
}

function ScreenFailed() {
  const { t } = useI18n()
  return (
    <div className="g-error" role="alert">
      <p>{t('common.error.crash')}</p>
      <Button variant="quiet" onClick={() => location.reload()}>{t('common.retry')}</Button>
    </div>
  )
}

/* ---------------------------------------------------------------- design kit (classes k-*)
   Answer first, proof one tap away. Type: 13, 16 and 20 px, and one large figure a screen.
   Orange (--galai) only for what Galai changes, steel blue (--base) only for the usual day.
   Nothing here computes a result: every figure arrives formatted, positions are only scaled. */

export type Provenance = 'model' | 'measured' | 'synthetic' | 'assumption'

/** A screen's heading block: eyebrow, title, one line under it, chips, and actions on the right. */
export function PageHeader({ title, sub, eyebrow, chips, actions, unitLine, unitChip, actionsAlsoTab }: {
  title: ReactNode; sub?: ReactNode; eyebrow?: ReactNode; chips?: ReactNode; actions?: ReactNode
  /** `sub` is the unit's name (and `unitChip`: the chips only mark it synthetic). Inside a unit the unit bar shows
   *  both, so on screen they are not repeated; on paper (no unit bar) they print. */
  unitLine?: boolean; unitChip?: boolean
  /** the actions open a screen that is also one of the unit's tabs: on a phone, where the tab bar carries it, they are left off */
  actionsAlsoTab?: boolean
}) {
  return (
    <header className="k-head">
      <div className="k-head-text">
        {eyebrow && <p className="k-eyebrow">{eyebrow}</p>}
        <h1 className="k-h1">{title}</h1>
        {sub && <p className={`k-sub${unitLine ? ' g-unit-line' : ''}`}>{sub}</p>}
        {chips && <p className={`k-chips${unitChip ? ' g-unit-line' : ''}`}>{chips}</p>}
      </div>
      {actions && <div className={`k-actions${actionsAlsoTab ? ' g-tab-dup' : ''}`}>{actions}</div>}
    </header>
  )
}

/** Where a figure comes from: a dashed chip (synthetic, model, measured, assumed), with its tooltip. */
export function ProvChip({ kind }: { kind: Provenance }) {
  const { t } = useI18n()
  return <span className={`k-chip k-chip-prov k-prov-${kind}`} title={t(`common.marker.${kind}Tip`)}>{t(`common.marker.${kind}`)}</span>
}

/** A state: a solid chip (proven, flagged, matches). The words come from the screen's own keys. */
export function StateChip({ tone = 'neutral', children }: { tone?: 'ok' | 'warn' | 'galai' | 'neutral'; children: ReactNode }) {
  return <span className={`k-chip k-chip-state k-state-${tone}`}>{children}</span>
}

/** Method, ranges and sources behind a figure: closed on screen, open on paper. */
export function HowWeKnow({ children, summary, open }: { children: ReactNode; summary?: ReactNode; open?: boolean }) {
  const { t } = useI18n()
  const ref = useOpenForPrint()
  return (
    <details className="k-how" ref={ref} open={open}>
      <summary>{summary ?? t('common.howWeKnow')}</summary>
      <div className="k-how-body">{children}</div>
    </details>
  )
}

/** The answer: one large figure, one sentence that names its reading, chips, then actions and a "How we know". */
export function LeadCard({ figure, sentence, eyebrow, chips, tone = 'galai', how, children }: {
  figure: ReactNode; sentence: ReactNode; eyebrow?: ReactNode; chips?: ReactNode
  tone?: 'galai' | 'base' | 'plain'; how?: ReactNode; children?: ReactNode
}) {
  return (
    <section className={`k-card k-lead k-lead-${tone}`}>
      {eyebrow && <p className="k-eyebrow">{eyebrow}</p>}
      <p className="k-fig">{figure}</p>
      <p className="k-lead-text">{sentence}</p>
      {children ? (
        <>
          {chips && <p className="k-chips">{chips}</p>}
          <div className="k-lead-more">{children}</div>
          {how && <HowWeKnow>{how}</HowWeKnow>}
        </>
      ) : (
        // nothing between them: the chips and "How we know" share one row (it opens below, across the card)
        (chips || how) && (
          <div className="k-lead-foot">
            {chips && <p className="k-chips">{chips}</p>}
            {how && <HowWeKnow>{how}</HowWeKnow>}
          </div>
        )
      )}
    </section>
  )
}

/** A card: one style for every block. `id` makes it a target for SectionIndex. */
export function KCard({ title, id, chips, children }: { title?: ReactNode; id?: string; chips?: ReactNode; children: ReactNode }) {
  return (
    <section className="k-card" id={id}>
      {(title || chips) && <h2 className="k-h2">{title}{chips && <> <span className="k-chips">{chips}</span></>}</h2>}
      {children}
    </section>
  )
}

/** One figure with its label. `direction` and `good` come from the data (the web never subtracts);
 *  `vs` is the comparison as the screen words it, for example the usual day's value. A value given as
 *  text never breaks; a value made of several figures (a range) passes each in <span className="k-nb">
 *  so it can wrap between them. In `vs`, wrap a figure in <span className="k-nb"> to keep it whole.
 *  Only the arrow carries the meaning: green when good, plain ink otherwise; the words stay ink-2. */
export function StatTile({ label, value, direction, good, vs, note, chip, tone }: {
  label: ReactNode; value: ReactNode; direction?: 'down' | 'up' | 'flat'; good?: boolean
  vs?: ReactNode; note?: ReactNode; chip?: ReactNode; tone?: 'galai' | 'base'
}) {
  const { t } = useI18n()
  const arrow = direction === 'down' ? '▼' : direction === 'up' ? '▲' : direction === 'flat' ? '=' : null
  return (
    <div className={`k-tile${tone ? ` k-tile-${tone}` : ''}`}>
      <div className="k-tile-label">{label}{chip && <> {chip}</>}</div>
      <div className="k-tile-value">{typeof value === 'string' || typeof value === 'number' ? <span className="k-nb">{value}</span> : value}</div>
      {(arrow || vs) && (
        <div className="k-tile-vs">
          {arrow && <><span className={`k-arrow${good ? ' k-good' : ''}`} aria-hidden="true">{arrow}</span><span className="g-sr">{t(`common.dir.${direction}`)}</span> </>}{vs}
        </div>
      )}
      {note && <div className="k-tile-note">{note}</div>}
    </div>
  )
}

/** Tiles in a row: four on a desktop, two on a phone. */
export function Tiles({ children }: { children: ReactNode }) {
  return <div className="k-tiles">{children}</div>
}

const pos = (v: number, min: number, max: number) => (max > min ? Math.min(100, Math.max(0, ((v - min) / (max - min)) * 100)) : 0)
/** A mark's label stays inside the bar's box at any position and in any language: once laid out, it is measured
 *  and placed centred on the mark but clamped to the track (shell/geometry.ts), and wraps if it is wider than the
 *  track. Before that first measure (and without layout) the near-end rule below keeps it inwards. */
const edge = (p: number) => (p < 15 ? ' k-at-start' : p > 85 ? ' k-at-end' : '')

function MarkLabel({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const em = ref.current
    const mark = em?.parentElement
    const track = mark?.parentElement
    if (!em || !mark || !track) return
    const place = () => {
      const tw = track.clientWidth
      if (!tw) return
      em.style.whiteSpace = 'nowrap'
      em.style.width = ''
      let w = em.offsetWidth
      if (w > tw) { em.style.whiteSpace = 'normal'; em.style.width = `${tw}px`; w = tw }
      const markX = mark.offsetLeft
      em.style.transform = 'none'
      em.style.right = 'auto'
      em.style.left = `${labelLeft(markX, w, tw) - markX}px`
    }
    place()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(place)
    ro.observe(track)
    return () => ro.disconnect()
  }, [children])
  return <em ref={ref}>{children}</em>
}

/** A range (low to high) on a scale, with an optional point (the estimate) and an optional mark (for example
 *  the simulated truth, or zero). `label` is the whole bar read aloud. */
export function RangeBar({ low, high, value, mark, min, max, fmt, label }: {
  low: number; high: number; value?: number; mark?: { at: number; label: ReactNode }
  min: number; max: number; fmt: (v: number) => ReactNode; label: string
}) {
  const a = pos(low, min, max), b = pos(high, min, max)
  // the scale's zero is named at the track's left end when the range itself starts further right
  const zero = min === 0 && low > 0
  return (
    <figure className="k-range" role="img" aria-label={label}>
      <div className="k-range-track" aria-hidden="true">
        <i className="k-range-span" style={{ left: `${a}%`, width: `${Math.max(b - a, 0.5)}%` }} />
        {value !== undefined && <b className="k-range-point" style={{ left: `${pos(value, min, max)}%` }} />}
        {mark && <s className={`k-range-mark${edge(pos(mark.at, min, max))}`} style={{ left: `${pos(mark.at, min, max)}%` }}><MarkLabel>{mark.label}</MarkLabel></s>}
      </div>
      <RangeEnds>
        <span data-at={a} data-order={0}>{fmt(low)}</span>
        {value !== undefined && <strong data-at={pos(value, min, max)} data-order={1}>{fmt(value)}</strong>}
        <span data-at={b} data-order={2}>{fmt(high)}</span>
        {zero && <span className="k-range-zero" data-at={0} data-order={3} data-optional="">0</span>}
      </RangeEnds>
    </figure>
  )
}

/** The labels under a range bar: once laid out, each sits under its own mark (low end, high end, the central
 *  value, and the scale's zero when shown), clamped to the track and moved to a further row where two would
 *  touch (shell/geometry.ts placeEnds). Before that first measure (and without layout) they sit in one row,
 *  low end left and high end right. */
function RangeEnds({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const cap = ref.current
    const track = cap?.previousElementSibling as HTMLElement | null
    if (!cap || !track) return
    const place = () => {
      const tw = track.clientWidth
      const els = [...cap.children] as HTMLElement[]
      els.forEach((e) => { e.hidden = false })
      if (!tw || !els.length || !els[0].offsetWidth) return
      const order = els.map((_, i) => i).sort((i, j) => Number(els[i].dataset.order) - Number(els[j].dataset.order))
      const spots = placeEnds(order.map((i) => ({ x: (Number(els[i].dataset.at) / 100) * tw, w: els[i].offsetWidth,
        optional: els[i].dataset.optional !== undefined })), tw)
      const lh = Math.max(...els.map((e) => e.offsetHeight))
      let rows = 1
      order.forEach((i, k) => {
        const s = spots[k]
        els[i].hidden = !s
        if (!s) return
        els[i].style.left = `${s.left}px`
        els[i].style.top = `${s.row * lh}px`
        rows = Math.max(rows, s.row + 1)
      })
      cap.style.height = `${rows * lh}px`
      cap.dataset.placed = ''
    }
    place()
    document.fonts?.ready.then(place)     // widths change once the web font is in
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(place)
    ro.observe(track)
    return () => ro.disconnect()
  }, [children])
  return <figcaption ref={ref} className="k-range-ends" aria-hidden="true">{children}</figcaption>
}

/** A value filling a bar, with up to two marks (for example "billed so far" and "contract demand less margin"). */
export function MeterBar({ value, max, min = 0, marks = [], valueLabel, label }: {
  value: number; max: number; min?: number
  marks?: { at: number; label: ReactNode; tone?: 'ink' | 'warn' | 'base' }[]
  valueLabel?: ReactNode; label: string
}) {
  return (
    <figure className="k-meter" role="img" aria-label={label}>
      <div className="k-meter-track" aria-hidden="true">
        <i className="k-meter-fill" style={{ width: `${pos(value, min, max)}%` }} />
        {marks.slice(0, 2).map((m, i) => (
          <s key={i} className={`k-meter-mark k-mark-${m.tone ?? 'ink'}${i === 1 ? ' k-below' : ''}${edge(pos(m.at, min, max))}`} style={{ left: `${pos(m.at, min, max)}%` }}>
            <MarkLabel>{m.label}</MarkLabel>
          </s>
        ))}
      </div>
      {valueLabel && <figcaption className="k-meter-value" aria-hidden="true">{valueLabel}</figcaption>}
    </figure>
  )
}

export interface RankedRow { key: string; label: ReactNode; value: number; display: ReactNode; cols: [ReactNode, ReactNode]; note?: ReactNode }

/** Rows ranked by a value: one hue, the bar, the value, and two side columns (for example cost and payback).
 *  A table underneath, so it reads as one. Rows arrive in the order to show. */
export function RankedBars({ head, rows, caption }: { head: [ReactNode, ReactNode, ReactNode, ReactNode]; rows: RankedRow[]; caption: ReactNode }) {
  const top = Math.max(...rows.map((r) => Math.abs(r.value)), 0)
  // explicit roles: on a phone the rows are laid out as a grid, which can drop a table's own semantics
  return (
    <div className="k-ranked">
      <table role="table">
        <caption className="g-sr">{caption}</caption>
        <thead role="rowgroup"><tr role="row">
          <th role="columnheader" scope="col">{head[0]}</th><th role="columnheader" scope="col">{head[1]}</th>
          <th role="columnheader" scope="col" className="r">{head[2]}</th><th role="columnheader" scope="col" className="r">{head[3]}</th>
        </tr></thead>
        <tbody role="rowgroup">
          {rows.map((r) => (
            <tr role="row" key={r.key}>
              <th role="rowheader" scope="row">{r.label}{r.note && <span className="k-ranked-note">{r.note}</span>}</th>
              <td role="cell" className="k-ranked-bar">
                <span className="k-ranked-track" aria-hidden="true">
                  <i className={r.value < 0 ? 'k-neg' : undefined} style={{ width: `${top > 0 ? (Math.abs(r.value) / top) * 100 : 0}%` }} />
                </span>
                <span className="k-ranked-val">{r.display}</span>
              </td>
              <td role="cell" className="r">{r.cols[0]}</td>
              <td role="cell" className="r">{r.cols[1]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export interface IndexItem { id: string; label: ReactNode; note?: ReactNode }

/** Fired on window with a section id to mark it in the "On this page" index (the tour, landing on a card). */
export const SECTION_EVENT = 'galai:section'

/** "On this page": a rail beside the content on a desktop, a row of chips above it on a phone.
 *  The item whose section is in view is marked; sections are any element with the item's id. */
export function SectionIndex({ items, children }: { items: IndexItem[]; children: ReactNode }) {
  const { t } = useI18n()
  const [on, setOn] = useState(items[0]?.id)
  const body = useRef<HTMLDivElement>(null)
  const tapped = useRef<string | null>(null)   // a section chosen in the index stays marked until the reader scrolls on
  useEffect(() => {
    let frame = 0
    const measure = () => {
      frame = 0
      const viewH = window.innerHeight
      const secs = items.flatMap((it) => {
        const el = document.getElementById(it.id)      // read each time: cards that load later are counted too
        if (!el) return []
        const r = el.getBoundingClientRect()
        return [{ id: it.id, top: r.top, bottom: r.bottom }]
      })
      if (tapped.current && secs.some((x) => x.id === tapped.current)) { setOn(tapped.current); return }
      const doc = document.documentElement
      const left = doc.scrollHeight > viewH ? doc.scrollHeight - viewH - window.scrollY : Infinity
      const id = activeSection(secs, viewH, left)
      if (id) setOn(id)
    }
    const soon = () => { if (!frame) frame = requestAnimationFrame(measure) }
    const reader = () => { tapped.current = null }     // the reader's own scrolling, not the index's smooth scroll
    // a section opened from elsewhere (the tour's step about a card) is marked as if chosen here
    const chosen = (e: Event) => { const id = (e as CustomEvent<string>).detail; if (items.some((it) => it.id === id)) { tapped.current = id; setOn(id) } }
    window.addEventListener(SECTION_EVENT, chosen)
    for (const ev of ['wheel', 'touchstart', 'keydown'] as const) window.addEventListener(ev, reader, { passive: true })
    window.addEventListener('scroll', soon, { passive: true })
    window.addEventListener('resize', soon)
    document.addEventListener('toggle', soon, true)    // a fold opening or closing moves everything below it
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(soon)
    if (body.current) ro?.observe(body.current)        // a card arriving or growing
    soon()
    return () => {
      window.removeEventListener('scroll', soon)
      window.removeEventListener('resize', soon)
      document.removeEventListener('toggle', soon, true)
      window.removeEventListener(SECTION_EVENT, chosen)
      for (const ev of ['wheel', 'touchstart', 'keydown'] as const) window.removeEventListener(ev, reader)
      ro?.disconnect()
      if (frame) cancelAnimationFrame(frame)
    }
  }, [items])
  const go = (id: string) => (e: React.MouseEvent) => {
    e.preventDefault()   // the hash is the route: scroll instead of navigating
    tapped.current = id
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    setOn(id)
  }
  return (
    <div className="k-indexed">
      <nav className="k-index" aria-label={t('common.onThisPage')}>
        {items.map((it) => (
          <a key={it.id} href={`#${it.id}`} onClick={go(it.id)} aria-current={on === it.id ? 'location' : undefined}>
            <span>{it.label}</span>{it.note && <small>{it.note}</small>}
          </a>
        ))}
      </nav>
      <div className="k-indexed-body" ref={body}>{children}</div>
    </div>
  )
}

/** The demo's one line, with the full note one tap away (same text as before, unchanged). */
export function DemoStrip() {
  const { t } = useI18n()
  return (
    <aside className="k-demo" aria-label={t('app.demoLabel')}>
      <span className="k-demo-line">{t('app.demoLine')}</span>
      <span className="k-demo-short" aria-hidden="true">{t('app.demoLineShort')}</span>{' '}
      <details className="k-demo-about">
        <summary>{t('app.demoLabel')}</summary>
        <p>{t('app.demoMode')} <a href={RUN_LOCALLY} target="_blank" rel="noreferrer">{t('common.runLocally')}</a>
          {' · '}<a href={REPO} target="_blank" rel="noopener noreferrer">{t('common.sourceCode')}</a></p>
      </details>
    </aside>
  )
}
