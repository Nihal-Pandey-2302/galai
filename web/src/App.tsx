// The shell: picks the screen for the hash, checks who may see it, and wraps it
// in the header and navigation (shell/chrome.tsx, menus in shell/nav.ts). Screens come from views/*/routes.tsx.
import { Suspense, useEffect, type ReactNode } from 'react'
import { useI18n } from './shell/i18n'
import { legacyRedirect, match, navigate, useHash } from './shell/router'
import { useSession } from './shell/session'
import { TourBar } from './views/tour/TourBar'
import { DemoStrip, Loading, ScreenBoundary } from './shell/ui'
import { useOpenAllForPrint } from './shell/print'
import { TopBar, UnitBar, UnitPhoneNav, UnitTabBar } from './shell/chrome'
import { allowed } from './shell/nav'
import { DEMO_ACCOUNTS, DEMO_PASSWORD } from './shell/api/mock'

export default function App() {
  const { path, query } = useHash()
  const { role, session, api, login } = useSession()
  useOpenAllForPrint()                                   // paper shows every folded box open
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
  if (route.chrome === 'print') return <main className="g-print">{api.mode === 'mock' && <DemoStrip />}{view}</main>
  return <Chrome params={params} bare={route.chrome === 'bare'}>{view}</Chrome>
}

function Chrome({ children, params = {}, bare = false }: { children: ReactNode; params?: Record<string, string>; bare?: boolean }) {
  const { api } = useSession()
  const inUnit = !!params.unit && !bare
  return (
    <>
      <TopBar bare={bare} />
      {api.mode === 'mock' && <DemoStrip />}
      {api.mode === 'mock' && <TourBar />}
      {inUnit && <UnitBar params={params} />}
      <main className={`g-main${inUnit ? ' g-in-unit' : ''}`}>
        {inUnit && <UnitPhoneNav params={params} />}
        {children}
        {inUnit && <UnitTabBar params={params} />}
      </main>
    </>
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
