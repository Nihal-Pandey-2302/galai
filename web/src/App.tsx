// The shell: picks the screen for the hash, checks who may see it, and wraps it
// in the header and navigation. Screens come from views/*/routes.tsx.
import { Suspense, useEffect, type ReactNode } from 'react'
import { LANGS, useI18n, type Lang } from './shell/i18n'
import { fill, legacyRedirect, match, navigate, ROUTES, useHash, type RouteDef } from './shell/router'
import { useSession } from './shell/session'
import { Loading, ScreenBoundary } from './shell/ui'
import { RUN_LOCALLY } from './shell/demo'
import { DEMO_ACCOUNTS, DEMO_PASSWORD } from './shell/api/mock'
import type { Role } from './shell/api/types'

function allowed(r: RouteDef, role: Role) {
  return r.roles.includes('public') || r.roles.includes(role)
}

export default function App() {
  const { path, query } = useHash()
  const { role, session, api, login } = useSession()
  const m = match(path)
  // demo mode only: '#/units?as=auditor' opens straight in, for shared demo links and screenshots
  const as = api.mode === 'mock' ? query.get('as') : null
  // demo mode: '?as=<role>' also replaces a demo session of another role (the owner following a link meant
  // for the auditor); an unknown role only signs in when no one is signed in, as before
  const asOther = !!as && !!session && `${as}@demo` in DEMO_ACCOUNTS && session.user.role !== as
  const signingIn = !!as && (!session || asOther)
  const needsLogin = !!m && !allowed(m.route, role) && !session && !as

  useEffect(() => {
    const legacy = legacyRedirect(location.hash)
    if (legacy) navigate(legacy)
    else if (signingIn) void login(`${as}@demo`, DEMO_PASSWORD).catch(() => navigate('/login'))
    else if (needsLogin) navigate(`/login?next=${encodeURIComponent(path)}`)
  }, [path, needsLogin, as, signingIn, session, login])

  if (!m) return <Chrome><NotFound /></Chrome>
  const { route, params } = m
  if (needsLogin || signingIn) return null
  if (!allowed(route, role)) return <Chrome params={params}><Forbidden /></Chrome>
  const View = route.view
  const view = <ScreenBoundary key={path}><Suspense fallback={<Loading />}><View params={params} query={query} navigate={navigate} /></Suspense></ScreenBoundary>
  if (route.chrome === 'print') return <main className="g-print">{api.mode === 'mock' && <DemoNote />}{view}</main>
  return <Chrome params={params} bare={route.chrome === 'bare'}>{view}</Chrome>
}

function Chrome({ children, params = {}, bare = false }: { children: ReactNode; params?: Record<string, string>; bare?: boolean }) {
  const { t, lang, setLang } = useI18n()
  const { role, session, logout, api } = useSession()
  const { path } = useHash()
  const visible = (place: 'top' | 'unit') => ROUTES
    .filter((r) => r.nav?.place === place && allowed(r, role) && !r.roles.includes('public'))
    .sort((a, b) => (a.nav!.order ?? 50) - (b.nav!.order ?? 50))
  const unitTabs = params.unit ? visible('unit') : []
  return (
    <>
      <header className="g-top">
        <div className="g-top-inner">
          <a className="g-brand" href="#/">Gal<i>ai</i></a>
          {!bare && (
            <nav className="g-nav" aria-label={t('app.menu')}>
              {visible('top').map((r) => (
                <a key={r.path} href={`#${r.path}`} aria-current={path === r.path ? 'page' : undefined}>{t(r.nav!.key)}</a>
              ))}
            </nav>
          )}
          <div className="g-top-right">
            <label className="g-sr" htmlFor="g-lang">{t('app.language')}</label>
            <select id="g-lang" value={lang} onChange={(e) => setLang(e.target.value as Lang)}>
              {(Object.keys(LANGS) as Lang[]).map((l) => <option key={l} value={l} lang={l}>{LANGS[l]}</option>)}
            </select>
            {session && !bare && (
              <button className="g-btn g-btn-quiet g-btn-small" onClick={() => { logout(); navigate('/login') }}>
                {t('app.signOut')}
              </button>
            )}
          </div>
        </div>
        {unitTabs.length > 0 && !bare && (
          <nav className="g-tabs" aria-label={t('app.unitMenu')}>
            {unitTabs.map((r) => {
              const href = fill(r.path, params)
              return <a key={r.path} href={`#${href}`} aria-current={path === href ? 'page' : undefined}>{t(r.nav!.key)}</a>
            })}
          </nav>
        )}
      </header>
      {api.mode === 'mock' && <DemoNote />}
      <main className="g-main">{children}</main>
    </>
  )
}

/** On every screen of the static demo: what it is, and where the live system is. */
function DemoNote() {
  const { t } = useI18n()
  return (
    <aside className="g-demo" aria-label={t('app.demoLabel')}>
      {t('app.demoMode')} <a href={RUN_LOCALLY} target="_blank" rel="noreferrer">{t('common.runLocally')}</a>
    </aside>
  )
}

function NotFound() {
  const { t } = useI18n()
  return <section className="g-page"><h1 className="g-h1">{t('app.notFound')}</h1><a href="#/">{t('app.home')}</a></section>
}

function Forbidden() {
  const { t } = useI18n()
  return <section className="g-page"><h1 className="g-h1">{t('app.forbidden')}</h1><a href="#/">{t('app.home')}</a></section>
}
