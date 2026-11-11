// The tour panel itself, loaded only in the static demo (StartHere.tsx). "Start here" (s18): a guided tour of the static demo for someone arriving cold. Eight steps,
// each one line and a link straight to the screen that shows it. Static demo only; hidden once
// dismissed (per browser), with a link to bring it back.
import { useState } from 'react'
import { useI18n } from '../../shell/i18n'
import { ROUTES } from '../../shell/router'
import { RUN_LOCALLY } from '../../shell/demo'
import './tour.css'

const HIDDEN = 'galai.tour.hidden'
const REPO = RUN_LOCALLY.split('/blob/')[0]
const DOCS = `${REPO}/blob/main/docs`

type Step = { key: string; href: string; external?: boolean; needs?: string }

// The demo's own units and screens; '?as=auditor' opens a signed-in screen without the sign-in page.
const STEPS: Step[] = [
  { key: 'bill', href: '#/demo/bill' },
  { key: 'plan', href: '#/s/demo-kolhapur_medium/tomorrow' },
  { key: 'alert', href: '#/s/demo-kolhapur_medium/live' },
  { key: 'heats', href: '#/u/kolhapur_medium/workbench?as=auditor' },
  { key: 'solar', href: '#/s/demo-kolhapur_medium' },
  { key: 'pilot', href: '#/pilot', needs: '/pilot' },
  { key: 'mv', href: '#/u/kolhapur_small/mv?as=auditor', needs: '/u/:unit/mv' },
  { key: 'docs', href: `${DOCS}/METHODOLOGY.md`, external: true },
]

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
  const steps = STEPS.filter((s) => !s.needs || ROUTES.some((r) => r.path === s.needs))
  return (
    <section className="tr" aria-labelledby="tr-title">
      <div className="tr-head">
        <h2 id="tr-title">{t('tour.title')}</h2>
        <button type="button" className="tr-link" onClick={() => set(true)}>{t('tour.hide')}</button>
      </div>
      <p className="tr-lead">{t('tour.lead')}</p>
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
