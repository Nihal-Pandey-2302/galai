// The tour bar itself (W6), loaded only while a tour is on. "Tour 3 of 8", the step's title and its one line,
// Back, Next and End. On a phone it is one line (count and title, a chevron that opens the one line, Next and
// End); Back sits with the opened line. A step about a folded card scrolls to it and opens it.
import { useEffect, useState } from 'react'
import { useI18n } from '../../shell/i18n'
import { SECTION_EVENT } from '../../shell/ui'
import { apply, back, end, next } from './state'
import { DOCS, tourSteps, type Step } from './steps'
import './tour.css'

export default function TourBarView({ step: i }: { step: number }) {
  const { t, fmt } = useI18n()
  const steps = tourSteps()
  const s = steps[i]
  // a new step mounts a new bar (TourBar keys it by step); the documents step has nothing on screen but
  // its links, so its line starts open and a phone shows them too
  const [open, setOpen] = useState(() => !!s?.external)
  useAnchor(s, i)
  if (!s) return null
  const last = i === steps.length - 1
  const what = t(`tour.step.${s.key}.what`)
  const links = s.external && (
    <span className="tb-links">
      <a href={s.href} target="_blank" rel="noopener noreferrer">{t(`tour.step.${s.key}.title`)}</a>
      {s.key === 'docs' && <a href={`${DOCS}/VALIDATION.md`} target="_blank" rel="noopener noreferrer">{t('tour.step.docs.also')}</a>}
    </span>
  )
  const backBtn = (cls: string) => (
    <button type="button" className={`tb-btn ${cls}`} disabled={i === 0} onClick={() => apply(back(steps, i))}>{t('tour.bar.back')}</button>
  )
  return (
    <aside className={`tb${open ? ' tb-open' : ''}`} aria-label={t('tour.bar.label')}>
      <div className="tb-row">
        <button type="button" className="tb-toggle" aria-expanded={open} aria-controls="tb-more" onClick={() => setOpen(!open)}>
          <span className="tb-count">{t('tour.bar.count', { n: fmt.num(i + 1), total: fmt.num(steps.length) })}</span>
          <span className="tb-title">{t(`tour.step.${s.key}.title`)}</span>
          <span className="tb-chev" aria-hidden="true" />
        </button>
        <span className="tb-what tb-wide">{what}{links && <> {links}</>}</span>
        <span className="tb-btns">
          {backBtn('tb-wide')}
          <button type="button" className="tb-btn tb-next" onClick={() => apply(next(steps, i))}>{t(last ? 'tour.bar.finish' : 'tour.bar.next')}</button>
          <button type="button" className="tb-btn" onClick={() => apply(end())}>{t('tour.bar.end')}</button>
        </span>
      </div>
      <div id="tb-more" className="tb-more">
        <span className="tb-what">{what}{links && <> {links}</>}</span>
        {backBtn('')}
      </div>
    </aside>
  )
}

/** On arriving at a step about a card (measured heats on the workbench), wait for the card, open it and
 *  bring it into view, once per arrival (the effect runs when the step changes). The card ids are the
 *  workbench's own (W4). */
function useAnchor(s: Step | undefined, i: number) {
  useEffect(() => {
    if (!s?.anchor) return
    const route = s.href.replace(/^#/, '').split('?')[0]
    let tries = 0
    const id = window.setInterval(() => {
      tries++
      const here = location.hash.replace(/^#/, '').split('?')[0] === route
      const el = here ? document.getElementById(s.anchor!) : null
      if (el) {
        if (el instanceof HTMLDetailsElement) el.open = true
        // land the card just under whatever stays on top (the header, and the bar where it is sticky)
        const top = [...document.querySelectorAll('.g-top, aside.tb')]
          .filter((x) => getComputedStyle(x).position === 'sticky').reduce((m, x) => Math.max(m, x.getBoundingClientRect().bottom), 0)
        window.scrollTo({ top: window.scrollY + el.getBoundingClientRect().top - top - 8 })
        window.dispatchEvent(new CustomEvent(SECTION_EVENT, { detail: s.anchor }))
        window.clearInterval(id)
      } else if (tries > 100) window.clearInterval(id)   // about 10 s: the screen never showed the card
    }, 100)
    return () => window.clearInterval(id)
  }, [s, i])
}
