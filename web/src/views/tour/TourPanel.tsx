// The tour panel itself, loaded only in the static demo (StartHere.tsx). "Start here" (s18): a guided tour of the static demo for someone arriving cold. Eight steps,
// each one line and a link straight to the screen that shows it. Static demo only; hidden once
// dismissed (per browser), with a link to bring it back.
import { useState } from 'react'
import { useI18n } from '../../shell/i18n'
import { startTour } from './state'
import { DOCS, tourSteps } from './steps'
import './tour.css'

const HIDDEN = 'galai.tour.hidden'

const read = () => { try { return localStorage.getItem(HIDDEN) === '1' } catch { return false } }

export default function TourPanel() {
  const { t } = useI18n()
  const [hidden, setHidden] = useState(read)
  const set = (v: boolean) => {
    setHidden(v)
    try { if (v) localStorage.setItem(HIDDEN, '1'); else localStorage.removeItem(HIDDEN) } catch { /* private window: this page only */ }
  }
  if (hidden) {
    return <p className="tr-show"><button type="button" className="tr-link" onClick={() => set(false)}>{t('tour.show')}</button></p>
  }
  const steps = tourSteps()
  return (
    <section className="tr" aria-labelledby="tr-title">
      <div className="tr-head">
        <h2 id="tr-title">{t('tour.title')}</h2>
        <button type="button" className="tr-link" onClick={() => set(true)}>{t('tour.hide')}</button>
      </div>
      <p className="tr-lead">{t('tour.lead')}</p>
      <p className="tr-start"><button type="button" className="g-btn g-btn-primary" onClick={startTour}>{t('tour.start')}</button></p>
      <ol className="tr-steps">
        {steps.map((s) => (
          <li key={s.key}>
            <a href={s.href} {...(s.external ? { target: '_blank', rel: 'noopener noreferrer' } : {})}>
              <b>{t(`tour.step.${s.key}.title`)}</b>
            </a>
            <span className="tr-what">{t(`tour.step.${s.key}.what`)}</span>
            <span className="tr-label">{t(`tour.step.${s.key}.label`)}</span>
            {s.key === 'docs' && (
              <a className="tr-also" href={`${DOCS}/VALIDATION.md`} target="_blank" rel="noopener noreferrer">{t('tour.step.docs.also')}</a>
            )}
          </li>
        ))}
      </ol>
    </section>
  )
}
