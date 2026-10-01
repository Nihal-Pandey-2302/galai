import { useEffect, useState } from 'react'
import type { TariffKey } from './data'
import { LANGS, useI18n, type Lang } from './i18n'
import { Auditor } from './views/Auditor'
import { Owner } from './views/Owner'
import { Plan } from './views/Plan'
import { WhatIf } from './views/WhatIf'

const TABS = ['plan', 'owner', 'auditor', 'whatif'] as const
type Tab = (typeof TABS)[number]

// #plan, #owner?tnerc ... so a screenshot or a shared link opens the same view
const readHash = (): { tab: Tab; tariff: TariffKey } => {
  const [tab, tariff] = location.hash.slice(1).split('?')
  return {
    tab: (TABS as readonly string[]).includes(tab) ? (tab as Tab) : 'plan',
    tariff: tariff === 'tnerc' ? 'tnerc' : 'msedcl',
  }
}

export default function App() {
  const { t, lang, setLang } = useI18n()
  const [state, setState] = useState(readHash)
  useEffect(() => {
    const on = () => setState(readHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  const go = (tab: Tab, tariff: TariffKey) => {
    location.hash = `${tab}${tariff === 'tnerc' ? '?tnerc' : ''}`
  }
  const { tab, tariff } = state

  return (
    <>
      <header className="top">
        <div className="top-inner">
          <div className="brand">
            <b>Gal<i>ai</i></b>
            <span className="muted small hide-sm">{t('app', 'tagline')}</span>
          </div>
          <div className="controls">
            <label className="tiny" htmlFor="tariff">{t('app', 'tariff')}</label>
            <select id="tariff" value={tariff} onChange={(e) => go(tab, e.target.value as TariffKey)}>
              <option value="msedcl">{t('app', 'msedcl')}</option>
              <option value="tnerc">{t('app', 'tnerc')}</option>
            </select>
            <div className="seg" role="group" aria-label={t('app', 'language')}>
              {(Object.keys(LANGS) as Lang[]).map((l) => (
                <button key={l} aria-pressed={lang === l} onClick={() => setLang(l)} lang={l}>{LANGS[l]}</button>
              ))}
            </div>
          </div>
        </div>
        <nav className="tabs" role="tablist">
          {TABS.map((k) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => go(k, tariff)}>{t('tabs', k)}</button>
          ))}
        </nav>
      </header>
      <main>
        {tab === 'plan' && <Plan tariff={tariff} />}
        {tab === 'owner' && <Owner tariff={tariff} />}
        {tab === 'auditor' && <Auditor tariff={tariff} />}
        {tab === 'whatif' && <WhatIf tariff={tariff} />}
      </main>
    </>
  )
}
