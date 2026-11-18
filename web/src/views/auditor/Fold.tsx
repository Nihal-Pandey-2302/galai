// A workbench card that folds to its one-line conclusion (redesign W4). The same card body renders
// inside the shell's Card on the pre-DPR, so the printed sheet is unchanged: `Box` picks the frame.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Card, Marker, ProvChip, type Provenance } from '../../shell'

/** Folding card: the title and the card's own conclusion on one line; the body opens below.
 *  `open` starts it open on a wide screen only (720 px and up); on a phone every card starts folded.
 *  Opens itself for printing and closes again after, like the kit's HowWeKnow. */
export function Fold({ id, title, line, chips, open, children }: {
  id: string; title: ReactNode; line?: ReactNode; chips?: ReactNode; open?: boolean; children: ReactNode
}) {
  const ref = useRef<HTMLDetailsElement>(null)
  const [start] = useState(() => !!open && (typeof window.matchMedia !== 'function' || window.matchMedia('(min-width: 720px)').matches))
  useEffect(() => {
    const el = ref.current
    if (!el) return
    let was = el.open
    const before = () => { was = el.open; el.open = true }
    const after = () => { el.open = was }
    window.addEventListener('beforeprint', before)
    window.addEventListener('afterprint', after)
    return () => { window.removeEventListener('beforeprint', before); window.removeEventListener('afterprint', after) }
  }, [])
  return (
    <details className="k-card r9-fold" id={id} ref={ref} open={start}>
      <summary>
        <h2 className="k-h2 r9-fold-title">{title}</h2>
        {line && <span className="r9-fold-line">{line}</span>}
        {chips && <span className="r9-fold-chips">{chips}</span>}
      </summary>
      <div className="r9-fold-body">{children}</div>
    </details>
  )
}

/** Where a card sits: folded on the workbench (`fold` given), or in the plain Card the pre-DPR prints. */
export interface FoldAt { id: string; /** start open on a wide screen */ open?: boolean }

export function Box({ fold, title, prov, line, state, children }: {
  fold?: FoldAt; title: ReactNode; prov?: Provenance; line?: ReactNode; state?: ReactNode; children: ReactNode
}) {
  if (!fold) return <Card title={prov ? <>{title} <Marker kind={prov} /></> : title}>{children}</Card>
  // folded on the workbench, whose header already says the unit is synthetic: only the other chips stand
  const chip = prov && prov !== 'synthetic' ? prov : undefined
  return (
    <Fold id={fold.id} open={fold.open} title={title} line={line}
      chips={(chip || state) && <>{state}{chip && <ProvChip kind={chip} />}</>}>
      {children}
    </Fold>
  )
}
