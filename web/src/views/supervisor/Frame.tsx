import type { ReactNode } from 'react'
import { Marker } from './shimui'
import { useI18n } from './shim'
import type { Share } from './api'
import { TABS, pathOf, type Tab } from './paths'
import './supervisor.css'


export function Frame({ share, tab, base, navigate, actions, children }: {
  share: Share | null; tab: Tab; base: string; navigate: (p: string) => void; actions?: ReactNode; children: ReactNode
}) {
  const { t } = useI18n()
  return (
    <div className="sv">
      <header className="sv-head no-print">
        <div>
          <div className="sv-unit">{share?.unit.name ?? ''}</div>
          <div className="sv-sub">
            {t(`supervisor.nav.${tab}`)}
            {share?.unit.synthetic && <> · <Marker kind="synthetic" /></>}
          </div>
        </div>
        <div className="sv-actions">{actions}</div>
      </header>
      <div className="sv-body">{children}</div>
      <nav className="sv-nav no-print" aria-label={t('supervisor.title')}>
        {TABS.map((k) => (
          <a key={k} href={`#${pathOf(base, k)}`} aria-current={k === tab ? 'page' : undefined}
            onClick={(e) => { e.preventDefault(); navigate(pathOf(base, k)) }}>
            <span className={`sv-ico ${k}`} aria-hidden="true" />
            {t(`supervisor.nav.${k}`)}
          </a>
        ))}
      </nav>
    </div>
  )
}

export function Status({ loading, error }: { loading: boolean; error: string | null }) {
  const { t } = useI18n()
  if (error) return <p className="sv-error" role="alert">{t('supervisor.error', { msg: error })}</p>
  if (loading) return <p className="sv-loading" aria-busy="true">{t('supervisor.loading')}</p>
  return null
}
