import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './fonts.css'
import './index.css'
import App from './App.tsx'
import { I18nProvider, initialLang, loadLang } from './shell/i18n.tsx'
import { SessionProvider } from './shell/session.tsx'

// Installed to the home screen (row P15): open at the supervisor's share link, not the sign-in page.
if (matchMedia('(display-mode: standalone)').matches && (!location.hash || location.hash === '#/')) {
  try {
    const last = localStorage.getItem('galai.sv.lastShare')
    if (last) location.hash = last
  } catch { /* storage blocked: the app's own start */ }
}

// The service worker keeps the app and the last plan seen for a weak signal (public/sw.js). Built app only:
// in development it would serve stale modules.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  addEventListener('load', () => { navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`).catch(() => undefined) })
}

// the chosen language's strings first, so a Hindi or Marathi reader never sees English flash past
loadLang(initialLang()).catch(() => undefined).then(() => createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <I18nProvider>
      <SessionProvider>
        <App />
      </SessionProvider>
    </I18nProvider>
  </StrictMode>,
))
