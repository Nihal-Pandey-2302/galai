import { useEffect, type ReactNode } from 'react'
import type { Share } from './api'
import { useOffline } from './offline'
import { TABS, pathOf, type Tab } from './paths'
import './supervisor.css'
import { Marker, unitName, useI18n } from '../../shell'

export function Frame({ share, tab, base, navigate, actions, children }: {
  share: Share | null; tab: Tab; base: string; navigate: (p: string) => void; actions?: ReactNode; children: ReactNode
}) {
  const { t } = useI18n()
  const inShare = base.startsWith('/s/')
  // an installed app opens at the share link it was installed from (main.tsx)
  useEffect(() => {
    if (base.startsWith('/s/')) try { localStorage.setItem('galai.sv.lastShare', pathOf(base, 'today')) } catch { /* ignore */ }
  }, [base])
  return (
    <div className="sv">
      <OfflineBanner />
      {/* the screen writes its own title line. Inside a unit the unit bar names the unit and marks it
          synthetic, so the frame adds only the screen's actions; on a share link (no unit bar) it names
          the unit and marks it synthetic itself */}
      {(inShare || actions) && (
        <header className="sv-head no-print">
          {inShare && (
            <div className="sv-unit">
              {share ? unitName(t, share.unit.key, share.unit.name) : ''}
              {share?.unit.synthetic && <> <Marker kind="synthetic" /></>}
            </div>
          )}
          {actions && <div className="sv-actions">{actions}</div>}
        </header>
      )}
      <div className="sv-body">{children}</div>
      {/* the strip is the only menu on a share link; inside a unit the shell's tabs carry the same screens */}
      {inShare && <nav className="sv-nav no-print" aria-label={t('supervisor.title')}>
        {TABS.map((k) => (
          <a key={k} href={`#${pathOf(base, k)}`} aria-current={k === tab ? 'page' : undefined}
            onClick={(e) => { e.preventDefault(); navigate(pathOf(base, k)) }}>
            <span className={`sv-ico ${k}`} aria-hidden="true" />
            {t(`supervisor.nav.${k}`)}
          </a>
        ))}
      </nav>}
    </div>
  )
}

export function Status({ loading, error }: { loading: boolean; error: string | null }) {
  const { t } = useI18n()
  if (error) return <p className="sv-error" role="alert">{t('supervisor.error', { msg: error })}</p>
  if (loading) return <p className="sv-loading" aria-busy="true">{t('supervisor.loading')}</p>
  return null
}

/** "Offline: plan from 07:42": the plan on screen is the copy this phone saved (public/sw.js). */
function OfflineBanner() {
  const { t } = useI18n()
  const { online, savedAt, label } = useOffline()
  if (online && savedAt === null) return null
  const key = !online ? (label ? 'supervisor.offline.from' : 'supervisor.offline.now') : 'supervisor.offline.weak'
  return <p className="sv-offline" role="status">{t(key, { time: label })}</p>
}
