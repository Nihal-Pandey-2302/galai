// Small shared pieces every screen uses. Styles in index.css (classes g-*).
import { Component, useEffect, useRef, type ErrorInfo, type ReactNode } from 'react'
import { ApiError } from './api/types'
import { RUN_LOCALLY } from './demo'
import { useI18n } from './i18n'
import { useSession } from './session'

export function Page({ title, sub, actions, children }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="g-page">
      <header className="g-page-head">
        <div>
          <h1 className="g-h1">{title}</h1>
          {sub && <p className="g-sub">{sub}</p>}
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
